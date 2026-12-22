import pytest

from inventory.models import Item, ItemType, Room
from sync.models import Discrepancy, ReconcileRun
from sync.reconcile import reconcile
from sync.sheet import HEADER, SheetRow, item_to_row
from sync.tasks import push_dirty_items, run_reconcile

pytestmark = pytest.mark.django_db
Kind = Discrepancy.Kind


@pytest.fixture
def base(fake_sheet):
    room = Room.objects.create(name="Учительская", prefix="TCH-NB", floor=1)
    Room.objects.create(name="Кухня", prefix="KITCH-NB", floor=3)
    chair = ItemType.objects.create(code="CH-YLW", name="Стул желтый")
    items = [
        Item.objects.create(inventory_code=f"TCH-NB-CH-YLW-{n}", room=room, item_type=chair)
        for n in (1, 2, 3)
    ]
    push_dirty_items.apply().get()  # the tab now mirrors the database
    return {"items": items, "room": room, "chair": chair, "ws": fake_sheet}


def set_cell(ws, item, column, value):
    row = next(r for r in ws.rows[1:] if r[0] == str(item.pk))
    row[HEADER.index(column)] = value


def kinds(run):
    return sorted(d.kind for d in run.discrepancies.all())


def test_identical_data_gives_no_discrepancies(base):
    run = reconcile("manual")
    assert run.status == ReconcileRun.Status.OK
    assert (run.rows_read, run.pending, kinds(run)) == (3, 0, [])


def test_changed_editable_column(base):
    item = base["items"][0]
    set_cell(base["ws"], item, "description", "Сломан")
    run = reconcile("manual")
    (d,) = run.discrepancies.all()
    assert (d.kind, d.item, d.sheet_row) == (Kind.CHANGED, item, 2)
    assert d.field_diffs == {"description": ["", "Сломан"]}


def test_values_equal_after_normalisation_are_not_a_diff(base):
    item = base["items"][0]
    set_cell(base["ws"], item, "inventory_code", " tch-nb-ch-ylw-1... ")
    set_cell(base["ws"], item, "room_prefix", "tch-nb")
    assert kinds(reconcile("manual")) == []


def test_derived_columns_are_ignored(base):
    item = base["items"][0]
    for column in ("type_name", "room_name", "floor", "updated_at"):
        set_cell(base["ws"], item, column, "что угодно")
    assert kinds(reconcile("manual")) == []


def test_new_row_without_id_is_sheet_only(base):
    base["ws"].rows.append(["", "TCH-NB-NEW-1", "CH-YLW", "", "TCH-NB", "", "", "Новый", "", ""])
    (d,) = reconcile("manual").discrepancies.all()
    assert (d.kind, d.sheet_row, d.reason) == (Kind.SHEET_ONLY, 5, "новая строка")
    assert d.sheet_values["inventory_code"] == "TCH-NB-NEW-1"


def test_row_for_a_deleted_item_is_sheet_only(base):
    base["ws"].rows.append(SheetRow(id="99999", inventory_code="GONE-1").to_values())
    (d,) = reconcile("manual").discrepancies.all()
    assert d.kind == Kind.SHEET_ONLY and "99999" in d.reason


def test_item_missing_from_the_sheet_is_db_only(base):
    item = base["items"][1]
    base["ws"].rows = [r for r in base["ws"].rows if r[0] != str(item.pk)]
    (d,) = reconcile("manual").discrepancies.all()
    assert (d.kind, d.item) == (Kind.DB_ONLY, item)


@pytest.mark.parametrize(
    ("mutate", "reason"),
    [
        (lambda ws, items: set_cell(ws, items[0], "room_prefix", "NOPE-NB"), "неизвестный префикс"),
        (lambda ws, items: set_cell(ws, items[0], "type_code", "XX"), "неизвестный код типа"),
        (
            lambda ws, items: set_cell(ws, items[0], "inventory_code", ""),
            "пустой инвентарный номер",
        ),
        (
            lambda ws, items: set_cell(ws, items[0], "inventory_code", items[1].inventory_code),
            "уже у другого предмета",
        ),
        (lambda ws, items: ws.rows.append(["abc", "X-1"]), "неверный id"),
        (lambda ws, items: ws.rows.append(ws.rows[1][:]), "повторяется"),
        (
            lambda ws, items: ws.rows.append(["", items[2].inventory_code]),
            "уже у другого предмета",
        ),
    ],
)
def test_invalid_rows(base, mutate, reason):
    mutate(base["ws"], base["items"])
    (d,) = reconcile("manual").discrepancies.all()
    assert d.kind == Kind.INVALID and reason in d.reason


def test_pending_items_are_not_reported(base):
    item = base["items"][0]
    item.description = "Изменено в приложении"
    item.save()  # push not run: the sheet still has the old value
    extra = Item.objects.create(inventory_code="TCH-NB-NEW-9")  # not in the sheet yet
    run = reconcile("manual")
    assert kinds(run) == [] and run.pending == 2
    assert extra.pk not in {d.item_id for d in run.discrepancies.all()}


def test_header_mismatch_fails_the_run(base):
    base["ws"].rows[0] = ["Инвентарный №", "Описание"]
    run = reconcile("schedule")
    assert run.status == ReconcileRun.Status.FAILED
    assert "SheetHeaderError" in run.error and run.finished_at is not None
    assert not run.discrepancies.exists()


def test_google_error_fails_the_run(base):
    base["ws"].fail_with = ConnectionError("network down")
    run = reconcile("manual")
    assert run.status == ReconcileRun.Status.FAILED and "network down" in run.error


def test_new_run_supersedes_open_discrepancies_of_older_runs(base):
    set_cell(base["ws"], base["items"][0], "description", "Сломан")
    first = reconcile("manual")
    resolved = Discrepancy.objects.create(
        run=first, kind=Kind.CHANGED, resolution=Discrepancy.Resolution.DISMISSED
    )
    second = reconcile("manual")
    old = first.discrepancies.exclude(pk=resolved.pk).get()
    assert old.resolution == Discrepancy.Resolution.SUPERSEDED
    resolved.refresh_from_db()
    assert resolved.resolution == Discrepancy.Resolution.DISMISSED
    assert second.discrepancies.get().resolution == Discrepancy.Resolution.OPEN


def test_failed_run_keeps_older_open_discrepancies(base):
    set_cell(base["ws"], base["items"][0], "description", "Сломан")
    first = reconcile("manual")
    base["ws"].fail_with = ConnectionError("down")
    reconcile("manual")
    assert first.discrepancies.get().resolution == Discrepancy.Resolution.OPEN


def test_run_reconcile_task(base):
    run_id = run_reconcile.apply(args=["schedule"]).get()
    run = ReconcileRun.objects.get(pk=run_id)
    assert run.trigger == "schedule" and run.status == ReconcileRun.Status.OK


def test_row_without_room_or_type_matches_item_without_them(fake_sheet):
    item = Item.objects.create(inventory_code="ОГ-1")
    fake_sheet.rows = [HEADER, item_to_row(Item.objects.get(pk=item.pk)).to_values()]
    Item.objects.filter(pk=item.pk).update(
        sheet_pushed_version=Item.objects.get(pk=item.pk).sheet_version
    )
    assert kinds(reconcile("manual")) == []
