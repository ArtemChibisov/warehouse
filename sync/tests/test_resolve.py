import pytest
from django.test import override_settings

from inventory.models import Item, ItemType, Room
from sync.models import Discrepancy
from sync.reconcile import reconcile
from sync.resolve import ResolveError, dismiss, push_db, take_sheet
from sync.sheet import HEADER, SheetRow, get_sheet_client
from sync.tasks import push_dirty_items

pytestmark = pytest.mark.django_db
Kind, Resolution = Discrepancy.Kind, Discrepancy.Resolution
DRIVE = "https://drive.google.com/file/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/view"


@pytest.fixture
def env(fake_sheet, admin_user, django_capture_on_commit_callbacks):
    room = Room.objects.create(name="Учительская", prefix="TCH-NB", floor=1)
    ItemType.objects.create(code="CH-YLW", name="Стул")
    item = Item.objects.create(inventory_code="TCH-NB-CH-YLW-1", room=room, description="Стул")
    push_dirty_items.apply().get()

    def act(action, discrepancy):
        with django_capture_on_commit_callbacks(execute=True):
            action(discrepancy, admin_user)
        discrepancy.refresh_from_db()

    return {"item": item, "ws": fake_sheet, "user": admin_user, "act": act}


def rows():
    return get_sheet_client().read_all()


def cell(ws, row_id, column, value):
    row = next(r for r in ws.rows[1:] if r[0] == row_id)
    row[HEADER.index(column)] = value


def only(kind):
    run = reconcile("manual")
    (d,) = run.discrepancies.all()
    assert d.kind == kind, (d.kind, d.reason)
    return d


def test_changed_take_sheet_updates_the_item_and_writes_back(env):
    item = env["item"]
    cell(env["ws"], str(item.pk), "description", "Сломан")
    cell(env["ws"], str(item.pk), "type_code", "ch-ylw")
    d = only(Kind.CHANGED)
    env["act"](take_sheet, d)
    item.refresh_from_db()
    assert (item.description, item.item_type.code) == ("Сломан", "CH-YLW")
    assert d.resolution == Resolution.TOOK_SHEET and d.resolved_by == env["user"]
    assert rows()[0].type_code == "CH-YLW" and not item.sheet_dirty
    assert reconcile("manual").discrepancies.count() == 0


def test_changed_take_sheet_with_a_bad_photo_link_is_refused(env):
    cell(env["ws"], str(env["item"].pk), "photo_url", "https://example.com/a.jpg")
    d = only(Kind.CHANGED)
    with pytest.raises(ResolveError, match="photo_url"):
        take_sheet(d, env["user"])
    d.refresh_from_db()
    assert d.resolution == Resolution.OPEN


def test_changed_push_db_overwrites_the_sheet(env):
    cell(env["ws"], str(env["item"].pk), "description", "Сломан")
    env["act"](push_db, only(Kind.CHANGED))
    assert rows()[0].description == "Стул"


def test_new_row_take_sheet_creates_the_item_in_that_same_row(env):
    env["ws"].rows.append(["", "TCH-NB-NEW-1", "CH-YLW", "", "TCH-NB", "", "", "Новый", DRIVE, ""])
    d = only(Kind.SHEET_ONLY)
    env["act"](take_sheet, d)
    new = Item.objects.get(inventory_code="TCH-NB-NEW-1")
    assert (new.room.prefix, new.item_type.code, new.photo_url) == ("TCH-NB", "CH-YLW", DRIVE)
    assert [r.id for r in rows()] == [
        str(env["item"].pk),
        str(new.pk),
    ]  # adopted, not appended twice
    assert not Item.objects.get(pk=new.pk).sheet_dirty
    assert reconcile("manual").discrepancies.count() == 0


def test_new_row_adopted_even_after_rows_above_it_moved(env):
    env["ws"].rows.append(["", "TCH-NB-NEW-1"])
    d = only(Kind.SHEET_ONLY)
    env["ws"].rows.insert(1, SheetRow(id="", inventory_code="OTHER-1").to_values())  # row shifted
    env["act"](take_sheet, d)
    new = Item.objects.get(inventory_code="TCH-NB-NEW-1")
    by_code = {r.inventory_code: r.id for r in rows()}
    assert by_code["TCH-NB-NEW-1"] == str(new.pk) and by_code["OTHER-1"] == ""


def test_row_of_a_deleted_item_take_sheet_recreates_it_in_place(env):
    env["ws"].rows.append(
        SheetRow(id="99999", inventory_code="GONE-1", description="Был").to_values()
    )
    env["act"](take_sheet, only(Kind.SHEET_ONLY))
    new = Item.objects.get(inventory_code="GONE-1")
    assert "99999" not in {r.id for r in rows()} and str(new.pk) in {r.id for r in rows()}


def test_sheet_only_push_db_removes_the_row(env):
    env["ws"].rows.append(["", "TCH-NB-NEW-1"])
    env["act"](push_db, only(Kind.SHEET_ONLY))
    assert [r.inventory_code for r in rows()] == ["TCH-NB-CH-YLW-1"]
    assert not Item.objects.filter(inventory_code="TCH-NB-NEW-1").exists()


def test_db_only_take_sheet_deletes_the_item(env):
    env["ws"].rows = [HEADER]
    env["act"](take_sheet, only(Kind.DB_ONLY))
    assert not Item.objects.exists()


def test_db_only_push_db_restores_the_row(env):
    env["ws"].rows = [HEADER]
    env["act"](push_db, only(Kind.DB_ONLY))
    assert [r.id for r in rows()] == [str(env["item"].pk)]


def test_invalid_row_cannot_be_taken(env):
    cell(env["ws"], str(env["item"].pk), "room_prefix", "NOPE")
    d = only(Kind.INVALID)
    with pytest.raises(ResolveError, match="нельзя взять"):
        take_sheet(d, env["user"])


def test_invalid_edit_of_an_item_can_be_overwritten_from_db(env):
    cell(env["ws"], str(env["item"].pk), "room_prefix", "NOPE")
    env["act"](push_db, only(Kind.INVALID))
    assert rows()[0].room_prefix == "TCH-NB"


def test_invalid_row_without_item_can_only_be_dismissed(env):
    env["ws"].rows.append(["abc", "X-1"])
    d = only(Kind.INVALID)
    with pytest.raises(ResolveError, match="только отклонить"):
        push_db(d, env["user"])
    env["act"](dismiss, d)
    assert d.resolution == Resolution.DISMISSED
    assert len(rows()) == 2  # the row stays in the sheet


def test_resolved_discrepancy_cannot_be_resolved_again(env):
    cell(env["ws"], str(env["item"].pk), "description", "Сломан")
    d = only(Kind.CHANGED)
    env["act"](dismiss, d)
    with pytest.raises(ResolveError, match="уже разобрано"):
        take_sheet(d, env["user"])


@override_settings(SHEET_SYNC_ENABLED=False)
def test_actions_that_write_need_sync_enabled(env):
    cell(env["ws"], str(env["item"].pk), "description", "Сломан")
    d = only(Kind.CHANGED)
    for action in (take_sheet, push_db):
        with pytest.raises(ResolveError, match="выключена"):
            action(d, env["user"])
    dismiss(d, env["user"])  # dismissing writes nothing to the sheet
