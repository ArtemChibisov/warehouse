"""Compare the app tab with the database (D-3, D-4). Nothing is applied: discrepancies are stored
for the admin to resolve.

Kinds:
* ``changed``: an editable column differs from the database (after normalisation);
* ``sheet_only``: a row with no id (added in the sheet) or with an id the database no longer has;
* ``db_only``: an item with no row in the sheet;
* ``invalid``: a row that cannot be applied (malformed or duplicate id, unknown room or type,
  empty code, a code another item already has).

Items changed in the app whose push has not landed yet are counted as pending, not reported.
"""

from django.db import transaction
from django.utils import timezone

from inventory.models import Item, ItemType, Room

from .models import Discrepancy, ReconcileRun
from .sheet import EDITABLE, HEADER, SheetRow, get_sheet_client, item_to_row

Kind = Discrepancy.Kind


def _sheet_values(row: SheetRow) -> dict:
    return dict(zip(HEADER, row.to_values(), strict=True))


def row_problem(row: SheetRow, room_prefixes: set, type_codes: set, codes: dict, item_id=None):
    """Why the sheet row cannot be written to the database, or None."""
    if not row.inventory_code:
        return "пустой инвентарный номер"
    owner = codes.get(row.inventory_code)
    if owner is not None and owner != item_id:
        return f"инвентарный номер {row.inventory_code} уже у другого предмета"
    if row.room_prefix and row.room_prefix not in room_prefixes:
        return f"неизвестный префикс помещения {row.room_prefix}"
    if row.type_code and row.type_code not in type_codes:
        return f"неизвестный код типа {row.type_code}"
    return None


def reconcile(trigger: str) -> ReconcileRun:
    run = ReconcileRun.objects.create(trigger=trigger)
    try:
        rows = get_sheet_client().read_all()
        found = _compare(rows)
    except Exception as exc:  # recorded for the admin; the banner shows a failed run
        run.status = ReconcileRun.Status.FAILED
        run.error = f"{type(exc).__name__}: {exc}"[:2000]
        run.finished_at = timezone.now()
        run.save()
        return run

    with transaction.atomic():
        Discrepancy.objects.filter(resolution=Discrepancy.Resolution.OPEN).exclude(run=run).update(
            resolution=Discrepancy.Resolution.SUPERSEDED
        )
        Discrepancy.objects.bulk_create(Discrepancy(run=run, **d) for d in found["discrepancies"])
        run.pending = found["pending"]
        run.rows_read = len(rows)
        run.status = ReconcileRun.Status.OK
        run.finished_at = timezone.now()
        run.save()
    return run


def _compare(rows: list[SheetRow]) -> dict:
    items = {i.pk: i for i in Item.objects.select_related("item_type", "room")}
    codes = {i.inventory_code: i.pk for i in items.values()}
    room_prefixes = set(Room.objects.values_list("prefix", flat=True))
    type_codes = set(ItemType.objects.values_list("code", flat=True))
    out, pending, seen = [], 0, set()

    def add(kind, row=None, item=None, reason="", diffs=None):
        out.append(
            {
                "kind": kind,
                "item": item,
                "sheet_row": row.row_number if row else None,
                "sheet_values": _sheet_values(row) if row else {},
                "field_diffs": diffs or {},
                "reason": reason[:300],
            }
        )

    for row in rows:
        try:
            item_id = row.item_id()
        except ValueError:
            add(Kind.INVALID, row, reason=f"неверный id «{row.id}»")
            continue
        if item_id is not None and item_id in seen:
            add(Kind.INVALID, row, items.get(item_id), reason=f"id {item_id} повторяется в таблице")
            continue
        item = items.get(item_id) if item_id is not None else None
        if item is None:
            problem = row_problem(row, room_prefixes, type_codes, codes)
            if problem:
                add(Kind.INVALID, row, reason=problem)
            else:
                reason = (
                    "новая строка" if item_id is None else f"предмета с id {item_id} нет в базе"
                )
                add(Kind.SHEET_ONLY, row, reason=reason)
            continue
        seen.add(item_id)
        if item.sheet_dirty:
            pending += 1
            continue
        db = item_to_row(item).editable()
        sheet = row.editable()
        diffs = {name: [db[name], sheet[name]] for name in EDITABLE if db[name] != sheet[name]}
        if not diffs:
            continue
        problem = row_problem(row, room_prefixes, type_codes, codes, item_id)
        if problem:
            add(Kind.INVALID, row, item, reason=problem, diffs=diffs)
        else:
            add(Kind.CHANGED, row, item, diffs=diffs)

    for item_id, item in items.items():
        if item_id in seen:
            continue
        if item.sheet_dirty:
            pending += 1
        else:
            add(Kind.DB_ONLY, item=item, reason="строки с этим id нет в таблице")
    return {"discrepancies": out, "pending": pending}
