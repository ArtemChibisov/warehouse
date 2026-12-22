import pytest
from django.contrib.auth.models import AnonymousUser, Group
from django.urls import reverse

from accounts.roles import ADMIN_GROUP, GUEST_GROUP, MANAGE_GUESTS_PERM, is_warehouse_admin

pytestmark = pytest.mark.django_db


def test_groups_have_expected_permissions():
    guest = {p.codename for p in Group.objects.get(name=GUEST_GROUP).permissions.all()}
    admin = {p.codename for p in Group.objects.get(name=ADMIN_GROUP).permissions.all()}
    assert guest == {"view_item", "view_room", "view_itemtype"}
    assert admin == guest | {
        "add_item",
        "change_item",
        "delete_item",
        "manage_guests",
        "resolve_discrepancy",
    }


@pytest.mark.parametrize("url", ["/", "/guests/", "/guests/new/"])
def test_anonymous_is_redirected_to_login(client, url):
    response = client.get(url)
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("login"))


def test_login_page_is_open(client):
    assert client.get(reverse("login")).status_code == 200


def test_login_and_logout(client, guest):
    from conftest import PASSWORD

    response = client.post(reverse("login"), {"username": "guest1", "password": PASSWORD})
    assert response.status_code == 302
    assert client.get("/").status_code == 200
    client.post(reverse("logout"))
    assert client.get("/").status_code == 302


def test_guest_sees_home_but_not_guest_pages(guest_client):
    home = guest_client.get("/")
    assert home.status_code == 200
    assert "Гости" not in home.content.decode()
    assert guest_client.get(reverse("accounts:guest_list")).status_code == 403


def test_admin_sees_guest_link(admin_client):
    assert "Гости" in admin_client.get("/").content.decode()


def test_is_warehouse_admin(guest, admin_user, make_user):
    superuser = make_user("root", is_superuser=True)
    inactive_admin = make_user("old", ADMIN_GROUP, is_active=False)
    assert is_warehouse_admin(admin_user)
    assert is_warehouse_admin(superuser)
    assert not is_warehouse_admin(guest)
    assert not is_warehouse_admin(inactive_admin)
    assert not is_warehouse_admin(AnonymousUser())
    assert admin_user.has_perm(MANAGE_GUESTS_PERM)
    assert not guest.has_perm(MANAGE_GUESTS_PERM)
