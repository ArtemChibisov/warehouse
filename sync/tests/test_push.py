"""Item changes reach the app tab after commit (Celery runs eagerly in tests)."""

import pytest
from django.db import transaction
from django.test import override_settings
from gspread.exceptions import APIError

from inventory.importers import apply_import, parse_workbook
from inventory.models import Item, ItemType, Room
from inventory.tests.test_import import build_workbook
from sync.sheet import get_sheet_client
from sync.tasks import (
    adopt_sheet_row,
    delete_item_row,
    drop_sheet_row,
    push_dirty_items,
    push_item,
    run_reconcile,
)

pytestmark = pytest.mark.django_db


def sheet():
    return {r.id: r for r in get_sheet_client().read_all()}


def fresh(item):
    return Item.objects.get(pk=item.pk)


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    """Run on_commit callbacks (the queued pushes) at the end of the block."""
    return lambda: django_capture_on_commit_callbacks(execute=True)


def test_create_update_delete_reach_the_sheet(commit):
    room = Room.objects.create(name="Учительская", prefix="TCH-NB", floor=1)
    with commit():
        item = Item.objects.create(inventory_code="TCH-NB-1", room=room, description="Стул")
    row = sheet()[str(item.pk)]
    assert (row.inventory_code, row.room_name, row.floor, row.description) == (
        "TCH-NB-1",
        "Учительская",
        "1",
        "Стул",
    )
    assert not fresh(item).sheet_dirty

    with commit():
        item.description = "Стул сломан"
        item.save()
    assert sheet()[str(item.pk)].description == "Стул сломан"
    assert len(sheet()) == 1

    with commit():
        item.delete()
    assert sheet() == {}


def test_nothing_is_sent_before_commit_or_after_rollback(commit, fake_sheet):
    with commit() as callbacks:
        with transaction.atomic():
            Item.objects.create(inventory_code="X-1")
            transaction.set_rollback(True)
    assert callbacks == []
    assert fake_sheet.rows == []


def test_new_item_is_dirty_until_pushed():
    item = Item.objects.create(inventory_code="X-1")  # on_commit never runs here
    assert fresh(item).sheet_dirty


def test_transient_google_error_is_retried(fake_sheet):
    # Without throw, eager Celery re-runs the task at once instead of waiting for the backoff.
    item = Item.objects.create(inventory_code="X-1")
    fake_sheet.fail_with = ConnectionError("blip")  # the first sheet call fails once
    result = push_item.apply(args=[item.pk], throw=False)
    assert result.state == "SUCCESS" and result.result == "pushed"
    assert not fresh(item).sheet_dirty


def test_persistent_google_error_gives_up_and_leaves_the_item_dirty(fake_sheet, monkeypatch):
    item = Item.objects.create(inventory_code="X-1")

    def always_fail(*args, **kwargs):
        raise ConnectionError("network down")

    monkeypatch.setattr(type(fake_sheet), "row_values", always_fail)
    # The eager retries re-raise unless propagation is off for the whole chain of attempts.
    monkeypatch.setattr(push_item.app.conf, "task_eager_propagates", False)
    result = push_item.apply(args=[item.pk], throw=False)
    assert result.state == "FAILURE"
    assert isinstance(result.result, ConnectionError)
    assert fresh(item).sheet_dirty


def test_wrong_header_is_not_retried(fake_sheet):
    from sync.sheet import SheetHeaderError

    fake_sheet.rows = [["something", "else"]]
    item = Item.objects.create(inventory_code="X-1")
    result = push_item.apply(args=[item.pk], throw=False)
    assert result.state == "FAILURE"
    assert isinstance(result.result, SheetHeaderError)
    assert fresh(item).sheet_dirty


def test_newer_change_during_push_keeps_the_item_dirty(fake_sheet, monkeypatch):
    item = Item.objects.create(inventory_code="X-1")
    original = type(get_sheet_client()).upsert

    def upsert_then_edit(self, row):
        original(self, row)
        # Someone saves the item while the push is writing.
        Item.objects.filter(pk=item.pk).update(sheet_version=999)

    monkeypatch.setattr(type(get_sheet_client()), "upsert", upsert_then_edit)
    push_item.apply(args=[item.pk]).get()
    assert fresh(item).sheet_dirty


def test_item_deleted_before_its_push_removes_the_row(fake_sheet):
    item = Item.objects.create(inventory_code="X-1")
    push_item.apply(args=[item.pk]).get()
    pk = item.pk
    Item.objects.filter(pk=pk).delete()  # bypasses signals: the queued push still runs
    assert push_item.apply(args=[pk]).get() == "deleted"
    assert sheet() == {}


def test_delete_of_an_unknown_row_is_harmless():
    assert delete_item_row.apply(args=[12345]).get() == "deleted"


def test_room_rename_pushes_its_items_in_one_batch(commit, fake_sheet):
    room = Room.objects.create(name="Кабинет", prefix="K1", floor=2)
    items = [Item.objects.create(inventory_code=f"K1-{n}", room=room) for n in range(3)]
    push_dirty_items.apply().get()
    fake_sheet.calls.clear()
    with commit():
        room.name = "Кабинет 2"
        room.save()
    assert {r.room_name for r in sheet().values()} == {"Кабинет 2"}
    assert fake_sheet.calls.count("batch_update") == 1 and "update" not in fake_sheet.calls
    assert not any(fresh(i).sheet_dirty for i in items)


def test_type_change_marks_its_items(commit):
    item_type = ItemType.objects.create(code="CH", name="Стул")
    with commit():
        item = Item.objects.create(inventory_code="X-1", item_type=item_type)
    with commit():
        item_type.name = "Стул пластиковый"
        item_type.save()
    assert sheet()[str(item.pk)].type_name == "Стул пластиковый"


def test_import_queues_one_bulk_push_instead_of_one_per_item(commit, fake_sheet):
    with commit() as callbacks:
        apply_import(parse_workbook(build_workbook()))
    assert len(callbacks) == 1
    assert len(sheet()) == Item.objects.count() == 10
    assert not Item.objects.exclude(sheet_pushed_version__gte=1).exists()
    assert "append_row" not in fake_sheet.calls


def test_dry_run_import_queues_nothing(commit):
    with commit() as callbacks:
        apply_import(parse_workbook(build_workbook()), dry_run=True)
    assert callbacks == []


@override_settings(SHEET_SYNC_ENABLED=False)
def test_disabled_sync_queues_nothing_but_marks_items(commit):
    with commit() as callbacks:
        item = Item.objects.create(inventory_code="X-1")
    assert callbacks == []
    assert fresh(item).sheet_dirty


def test_push_dirty_items_pushes_only_dirty_ones(fake_sheet):
    a = Item.objects.create(inventory_code="A-1")
    push_dirty_items.apply().get()
    b = Item.objects.create(inventory_code="B-1")
    assert push_dirty_items.apply().get() == 1
    assert set(sheet()) == {str(a.pk), str(b.pk)}
    assert push_dirty_items.apply().get() == 0


def test_api_error_class_is_retryable():
    from sync.tasks import RETRY

    assert APIError in RETRY["autoretry_for"]


@pytest.mark.parametrize(
    "task",
    [push_item, delete_item_row, push_dirty_items, adopt_sheet_row, drop_sheet_row, run_reconcile],
)
def test_sheet_tasks_are_routed_to_the_single_sheet_queue(task):
    route = task.app.amqp.router.route({}, task.name)
    assert route["queue"].name == "sheet"
