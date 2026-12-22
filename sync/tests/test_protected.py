import pytest
from django.core.management import call_command
from django.core.management.base import SystemCheckError
from django.test import override_settings

from inventory.models import Item
from sync.reconcile import reconcile
from sync.sheet import ProtectedSheetError, get_sheet_client
from sync.tasks import push_item

ORIGINAL = "original-sheet-id"


@override_settings(GOOGLE_SHEET_ID=ORIGINAL, GOOGLE_SHEET_PROTECTED_IDS=[ORIGINAL])
def test_protected_sheet_is_never_opened(fake_sheet):
    with pytest.raises(ProtectedSheetError):
        get_sheet_client()
    assert fake_sheet.calls == []


@override_settings(GOOGLE_SHEET_ID=ORIGINAL, GOOGLE_SHEET_PROTECTED_IDS=[ORIGINAL])
@pytest.mark.django_db
def test_push_to_a_protected_sheet_fails_without_retrying(fake_sheet):
    item = Item.objects.create(inventory_code="X-1")
    result = push_item.apply(args=[item.pk], throw=False)
    assert result.state == "FAILURE" and isinstance(result.result, ProtectedSheetError)
    assert fake_sheet.calls == []
    assert Item.objects.get(pk=item.pk).sheet_dirty


@override_settings(GOOGLE_SHEET_ID=ORIGINAL, GOOGLE_SHEET_PROTECTED_IDS=[ORIGINAL])
@pytest.mark.django_db
def test_reconcile_against_a_protected_sheet_fails_the_run(fake_sheet):
    run = reconcile("manual")
    assert run.status == "failed" and "ProtectedSheetError" in run.error


@override_settings(GOOGLE_SHEET_ID="copy-id", GOOGLE_SHEET_PROTECTED_IDS=[ORIGINAL])
def test_the_copy_is_allowed(fake_sheet):
    get_sheet_client().ensure_header()
    assert fake_sheet.rows


@override_settings(GOOGLE_SHEET_ID=ORIGINAL, GOOGLE_SHEET_PROTECTED_IDS=[ORIGINAL])
def test_system_check_fails_on_a_protected_sheet():
    with pytest.raises(SystemCheckError, match="sync.E001"):
        call_command("check")


@override_settings(GOOGLE_SHEET_ID="copy-id", GOOGLE_SHEET_PROTECTED_IDS=[ORIGINAL])
def test_system_check_passes_on_the_copy():
    call_command("check")
