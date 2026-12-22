"""Sheet writes. All of them run on the "sheet" queue, one at a time (CELERY_TASK_ROUTES, D-17).

A task reads the item from the database when it runs, so a retried old task never writes stale
data. Network and API errors are retried with backoff; a wrong header is not retried, it needs a
person.
"""

import requests
from celery import shared_task
from django.db.models import F
from gspread.exceptions import APIError

from inventory.models import Item

from .sheet import get_sheet_client, item_to_row

RETRY = {
    "autoretry_for": (
        APIError,
        requests.exceptions.RequestException,
        ConnectionError,
        TimeoutError,
    ),
    "retry_backoff": True,
    "retry_backoff_max": 600,
    "retry_jitter": True,
    "max_retries": 8,
}


def _items():
    return Item.objects.select_related("item_type", "room")


def record_pushed(item: Item) -> None:
    # Only if no newer change arrived while we were writing; that change has its own push queued.
    Item.objects.filter(pk=item.pk, sheet_version=item.sheet_version).update(
        sheet_pushed_version=item.sheet_version
    )


@shared_task(**RETRY)
def push_item(item_id: int) -> str:
    item = _items().filter(pk=item_id).first()
    client = get_sheet_client()
    if item is None:  # deleted before the push ran
        client.delete(item_id)
        return "deleted"
    client.upsert(item_to_row(item))
    record_pushed(item)
    return "pushed"


@shared_task(**RETRY)
def delete_item_row(item_id: int) -> str:
    get_sheet_client().delete(item_id)
    return "deleted"


@shared_task(**RETRY)
def push_dirty_items() -> int:
    """Push every item whose latest change is not in the sheet yet, in one batch."""
    items = list(_items().exclude(sheet_version=F("sheet_pushed_version")))
    if items:
        get_sheet_client().upsert_many([item_to_row(item) for item in items])
        for item in items:
            record_pushed(item)
    return len(items)


@shared_task
def run_reconcile(trigger: str = "schedule") -> int:
    """Runs on the sheet queue too, so it reads the tab after the pushes queued before it."""
    from .reconcile import reconcile

    return reconcile(trigger).pk


@shared_task(**RETRY)
def adopt_sheet_row(item_id: int, row_id: str, inventory_code: str) -> str:
    """Write an item created from a sheet row into that same row (it had no id, or a dead one),
    so the next reconcile does not see the row twice."""
    item = _items().filter(pk=item_id).first()
    if item is None:
        return "missing"
    client = get_sheet_client()
    number = client.find_row_number(row_id, inventory_code)
    if number is None:
        client.upsert(item_to_row(item))
    else:
        client.write_row(number, item_to_row(item))
    record_pushed(item)
    return "adopted"


@shared_task(**RETRY)
def drop_sheet_row(row_id: str, inventory_code: str) -> str:
    """Remove a row the database does not have (resolution "push from DB" for sheet-only rows)."""
    client = get_sheet_client()
    number = client.find_row_number(row_id, inventory_code)
    if number is None:
        return "missing"
    client.delete_row_number(number)
    return "deleted"
