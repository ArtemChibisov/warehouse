import pytest
from django.contrib.auth.models import Group, User
from django.urls import reverse

from accounts.roles import ADMIN_GROUP, GUEST_GROUP
from conftest import PASSWORD

pytestmark = pytest.mark.django_db

NEW_PASSWORD = "Another-pass-456"


def test_list_shows_only_guests(admin_client, guest, make_user):
    # Every hidden user is also in the guest group, so the exclusions themselves are tested.
    make_user("admin2", ADMIN_GROUP).groups.add(Group.objects.get(name=GUEST_GROUP))
    make_user("root", GUEST_GROUP, is_superuser=True)
    make_user("staffguest", GUEST_GROUP, is_staff=True)
    response = admin_client.get(reverse("accounts:guest_list"))
    assert [u.username for u in response.context["guests"]] == ["guest1"]


def test_admin_creates_guest_who_can_log_in(admin_client, client):
    response = admin_client.post(
        reverse("accounts:guest_create"),
        {"username": "teacher", "password1": NEW_PASSWORD, "password2": NEW_PASSWORD},
    )
    assert response.status_code == 302
    user = User.objects.get(username="teacher")
    assert list(user.groups.values_list("name", flat=True)) == [GUEST_GROUP]
    assert not user.is_staff and not user.is_superuser
    assert client.login(username="teacher", password=NEW_PASSWORD)


def test_create_guest_rejects_mismatched_passwords(admin_client):
    response = admin_client.post(
        reverse("accounts:guest_create"),
        {"username": "teacher", "password1": NEW_PASSWORD, "password2": "other-Pass-789"},
    )
    assert response.status_code == 200
    assert not User.objects.filter(username="teacher").exists()


def test_admin_resets_guest_password(admin_client, client, guest):
    response = admin_client.post(
        reverse("accounts:guest_password", args=[guest.pk]),
        {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
    )
    assert response.status_code == 302
    assert client.login(username="guest1", password=NEW_PASSWORD)


def test_deactivated_guest_cannot_log_in_and_can_be_reactivated(admin_client, client, guest):
    url = reverse("accounts:guest_toggle", args=[guest.pk])
    admin_client.post(url)
    guest.refresh_from_db()
    assert not guest.is_active
    assert not client.login(username="guest1", password=PASSWORD)
    admin_client.post(url)
    guest.refresh_from_db()
    assert guest.is_active


def test_toggle_requires_post(admin_client, guest):
    assert admin_client.get(reverse("accounts:guest_toggle", args=[guest.pk])).status_code == 405


@pytest.mark.parametrize("target", ["other_admin", "superuser"])
def test_admin_cannot_touch_admins_or_superusers(admin_client, make_user, target):
    # A guest promoted later keeps the guest group, so only the exclusions protect them.
    if target == "other_admin":
        user = make_user("admin2", ADMIN_GROUP)
        user.groups.add(Group.objects.get(name=GUEST_GROUP))
    else:
        user = make_user("root", GUEST_GROUP, is_superuser=True)
    pw = admin_client.post(
        reverse("accounts:guest_password", args=[user.pk]),
        {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
    )
    toggle = admin_client.post(reverse("accounts:guest_toggle", args=[user.pk]))
    assert pw.status_code == 404 and toggle.status_code == 404
    user.refresh_from_db()
    assert user.is_active and user.check_password(PASSWORD)


@pytest.mark.parametrize("name", ["guest_list", "guest_create"])
def test_guest_gets_403(guest_client, name):
    assert guest_client.get(reverse(f"accounts:{name}")).status_code == 403


def test_guest_cannot_reset_other_guest(guest_client, make_user):
    other = make_user("guest2", GUEST_GROUP)
    url = reverse("accounts:guest_password", args=[other.pk])
    assert guest_client.get(url).status_code == 403


def test_guest_gets_403_not_404_for_unknown_id(guest_client):
    # Permission is checked before the lookup, so ids cannot be probed.
    url = reverse("accounts:guest_password", args=[999999])
    assert guest_client.get(url).status_code == 403


def test_guest_cannot_toggle_other_guest(guest_client, make_user):
    other = make_user("guest2", GUEST_GROUP)
    response = guest_client.post(reverse("accounts:guest_toggle", args=[other.pk]))
    assert response.status_code == 403
    other.refresh_from_db()
    assert other.is_active
