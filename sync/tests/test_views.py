import pytest
from django.urls import reverse

from inventory.models import Item
from sync.models import Discrepancy, ReconcileRun
from sync.sheet import HEADER
from sync.tasks import push_dirty_items

pytestmark = pytest.mark.django_db


@pytest.fixture
def changed(fake_sheet):
    item = Item.objects.create(inventory_code="X-1", description="Стул")
    push_dirty_items.apply().get()
    fake_sheet.rows[1][HEADER.index("description")] = "Сломан"
    return item


@pytest.mark.parametrize(
    ("method", "name", "args"),
    [
        ("get", "discrepancies", []),
        ("get", "run_status", []),
        ("post", "run_now", []),
        ("post", "resolve", [1, "dismiss"]),
    ],
)
def test_guest_gets_403(guest_client, method, name, args):
    response = getattr(guest_client, method)(reverse(f"sync:{name}", args=args))
    assert response.status_code == 403


def test_run_now_then_page_lists_the_discrepancy(admin_client, changed):
    response = admin_client.post(reverse("sync:run_now"))  # eager: the reconcile runs at once
    assert response.status_code == 302
    page = admin_client.get(reverse("sync:discrepancies"))
    body = page.content.decode()
    assert "изменено в таблице" in body and "«Стул» → таблица «Сломан»" in body
    assert ReconcileRun.objects.get().trigger == "manual"


def test_run_now_needs_post(admin_client):
    assert admin_client.get(reverse("sync:run_now")).status_code == 405


def test_status_reloads_the_page_when_the_run_is_done(admin_client, changed):
    admin_client.post(reverse("sync:run_now"))
    response = admin_client.get(reverse("sync:run_status"))
    assert response.status_code == 204 and response["HX-Refresh"] == "true"


def test_status_keeps_polling_while_a_run_is_going(admin_client):
    ReconcileRun.objects.create(trigger="manual")  # status: running
    response = admin_client.get(reverse("sync:run_status"))
    assert response.status_code == 200 and "Сверка идёт" in response.content.decode()


def test_resolve_from_the_page(admin_client, changed):
    admin_client.post(reverse("sync:run_now"))
    d = Discrepancy.objects.get()
    response = admin_client.post(reverse("sync:resolve", args=[d.pk, "dismiss"]))
    assert response.status_code == 302
    d.refresh_from_db()
    assert d.resolution == Discrepancy.Resolution.DISMISSED


def test_unknown_action_is_404(admin_client, changed):
    admin_client.post(reverse("sync:run_now"))
    d = Discrepancy.objects.get()
    assert admin_client.post(reverse("sync:resolve", args=[d.pk, "explode"])).status_code == 404


def test_resolve_error_is_shown_as_a_message(admin_client, changed):
    admin_client.post(reverse("sync:run_now"))
    d = Discrepancy.objects.get()
    admin_client.post(reverse("sync:resolve", args=[d.pk, "dismiss"]))
    response = admin_client.post(reverse("sync:resolve", args=[d.pk, "dismiss"]), follow=True)
    assert "уже разобрано" in response.content.decode()


def test_banner_and_nav_only_for_admins(admin_client, guest, changed):
    from django.test import Client

    admin_client.post(reverse("sync:run_now"))
    admin_home = admin_client.get("/").content.decode()
    assert "Таблица и база расходятся: 1" in admin_home and "Сверка</a>" in admin_home
    other = Client()  # admin_client and guest_client would share one test client
    other.force_login(guest)
    guest_home = other.get("/").content.decode()
    assert "расходятся" not in guest_home and "Сверка</a>" not in guest_home


def test_banner_for_a_failed_run(admin_client, fake_sheet):
    fake_sheet.rows = [["wrong header"]]
    admin_client.post(reverse("sync:run_now"))
    assert "сверка с таблицей не удалась" in admin_client.get("/").content.decode()


def test_no_banner_without_discrepancies(admin_client, fake_sheet):
    Item.objects.create(inventory_code="X-1")
    push_dirty_items.apply().get()
    admin_client.post(reverse("sync:run_now"))
    assert "расходятся" not in admin_client.get("/").content.decode()
