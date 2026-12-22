"""Item changes → the app tab (D-9). Tasks are queued only after the transaction commits.

Every change bumps ``Item.sheet_version`` (so reconcile can tell "not pushed yet" from a real
discrepancy) and queues a push. Inside ``bulk_changes()`` (import) the per-item tasks are skipped
and one ``push_dirty_items`` goes out after commit instead.
"""

from contextlib import contextmanager
from contextvars import ContextVar

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from inventory.models import Item, ItemType, Room

_bulk = ContextVar("sheet_bulk_changes", default=False)
_quiet = ContextVar("sheet_no_push", default=False)


@contextmanager
def no_push():
    """Changes inside are marked "not pushed" but queue nothing: the caller queues its own task."""
    token = _quiet.set(True)
    try:
        yield
    finally:
        _quiet.reset(token)


@contextmanager
def bulk_changes():
    token = _bulk.set(True)
    try:
        yield
    finally:
        _bulk.reset(token)
    _queue_on_commit(_push_dirty)


def _queue_on_commit(func, *args) -> None:
    if settings.SHEET_SYNC_ENABLED and not _quiet.get():
        transaction.on_commit(lambda: func(*args))


def _push_item(item_id: int) -> None:
    from .tasks import push_item

    push_item.delay(item_id)


def _delete_row(item_id: int) -> None:
    from .tasks import delete_item_row

    delete_item_row.delay(item_id)


def _push_dirty() -> None:
    from .tasks import push_dirty_items

    push_dirty_items.delay()


def _mark_dirty(items) -> None:
    # QuerySet.update on purpose: it bumps only the version and fires no signals (D-9 exception).
    items.update(sheet_version=F("sheet_version") + 1)


@receiver(post_save, sender=Item)
def item_saved(sender, instance, raw=False, **kwargs):
    if raw:  # loaddata
        return
    _mark_dirty(Item.objects.filter(pk=instance.pk))
    if not _bulk.get():
        _queue_on_commit(_push_item, instance.pk)


@receiver(post_delete, sender=Item)
def item_deleted(sender, instance, **kwargs):
    _queue_on_commit(_delete_row, instance.pk)


@receiver(post_save, sender=Room)
@receiver(post_save, sender=ItemType)
def reference_saved(sender, instance, raw=False, created=False, **kwargs):
    # Room and type names, prefixes and floors are copied into every row of their items.
    if raw or created:
        return
    lookup = {"room": instance} if sender is Room else {"item_type": instance}
    _mark_dirty(Item.objects.filter(**lookup))
    if not _bulk.get():
        _queue_on_commit(_push_dirty)
