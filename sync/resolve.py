"""Admin decisions on discrepancies (D-4). Every write to the database goes through ``ItemForm``,
so a sheet value gets the same validation as a value typed in the app."""

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from inventory.forms import ItemForm
from inventory.models import ItemType, Room

from .models import Discrepancy
from .signals import no_push

Kind = Discrepancy.Kind
Resolution = Discrepancy.Resolution


class ResolveError(Exception):
    """The action cannot be applied; the message is shown to the admin."""


def _queue(task, *args) -> None:
    transaction.on_commit(lambda: task.delay(*args))


def _require_sync() -> None:
    if not settings.SHEET_SYNC_ENABLED:
        raise ResolveError("Синхронизация с таблицей выключена.")


def _form(values: dict, instance=None) -> ItemForm:
    room = Room.objects.filter(prefix=values.get("room_prefix")).first()
    item_type = ItemType.objects.filter(code=values.get("type_code")).first()
    data = {
        "inventory_code": values.get("inventory_code", ""),
        "room": room.pk if room and values.get("room_prefix") else "",
        "item_type": item_type.pk if item_type and values.get("type_code") else "",
        "description": values.get("description", ""),
        "photo_url": values.get("photo_url", ""),
    }
    form = ItemForm(data=data, instance=instance)
    if not form.is_valid():
        errors = "; ".join(f"{field}: {' '.join(msgs)}" for field, msgs in form.errors.items())
        raise ResolveError(f"Строку из таблицы нельзя записать: {errors}")
    return form


def _close(discrepancy: Discrepancy, resolution: str, user) -> None:
    discrepancy.resolution = resolution
    discrepancy.resolved_by = user
    discrepancy.resolved_at = timezone.now()
    discrepancy.save(update_fields=["item", "resolution", "resolved_by", "resolved_at"])


def _check_open(discrepancy: Discrepancy) -> None:
    if discrepancy.resolution != Resolution.OPEN:
        raise ResolveError("Это расхождение уже разобрано.")


@transaction.atomic
def take_sheet(discrepancy: Discrepancy, user) -> None:
    """Make the database match the sheet row."""
    from .tasks import adopt_sheet_row

    _check_open(discrepancy)
    _require_sync()
    values = discrepancy.sheet_values
    if discrepancy.kind == Kind.INVALID:
        raise ResolveError("Строку с ошибкой нельзя взять: исправьте её в таблице или отклоните.")
    if discrepancy.kind == Kind.DB_ONLY:
        if discrepancy.item is None:
            raise ResolveError("Предмет уже удалён.")
        item, discrepancy.item = discrepancy.item, None  # the FK would point at a deleted row
        item.delete()  # the sheet has no row for it: remove it from the database too
    elif discrepancy.kind == Kind.CHANGED:
        if discrepancy.item is None:
            raise ResolveError("Предмет удалён после сверки.")
        _form(values, instance=discrepancy.item).save()  # the push writes the normalised row back
    elif discrepancy.kind == Kind.SHEET_ONLY:
        with no_push():  # a plain push would append a second row; adopt the existing one instead
            item = _form(values).save()
        _queue(adopt_sheet_row, item.pk, values.get("id", ""), values.get("inventory_code", ""))
    _close(discrepancy, Resolution.TOOK_SHEET, user)


@transaction.atomic
def push_db(discrepancy: Discrepancy, user) -> None:
    """Make the sheet match the database."""
    from .tasks import drop_sheet_row, push_item

    _check_open(discrepancy)
    _require_sync()
    values = discrepancy.sheet_values
    if discrepancy.kind == Kind.SHEET_ONLY:
        _queue(drop_sheet_row, values.get("id", ""), values.get("inventory_code", ""))
    elif discrepancy.item is not None:  # changed, db_only, or an invalid edit of an existing item
        _queue(push_item, discrepancy.item.pk)
    else:
        raise ResolveError("Для этой строки в базе ничего нет: её можно только отклонить.")
    _close(discrepancy, Resolution.PUSHED_DB, user)


def dismiss(discrepancy: Discrepancy, user) -> None:
    _check_open(discrepancy)
    _close(discrepancy, Resolution.DISMISSED, user)


ACTIONS = {"take_sheet": take_sheet, "push_db": push_db, "dismiss": dismiss}
