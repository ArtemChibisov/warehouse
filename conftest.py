import pytest
from django.contrib.auth.models import Group, User

from accounts.roles import ADMIN_GROUP, GUEST_GROUP

PASSWORD = "test-pass-123"


@pytest.fixture
def make_user(db):
    def make(username: str, group: str | None = None, **extra) -> User:
        user = User.objects.create_user(username=username, password=PASSWORD, **extra)
        if group:
            user.groups.add(Group.objects.get(name=group))
        return user

    return make


@pytest.fixture
def guest(make_user):
    return make_user("guest1", GUEST_GROUP)


@pytest.fixture
def admin_user(make_user):
    return make_user("admin1", ADMIN_GROUP)


@pytest.fixture
def guest_client(client, guest):
    client.force_login(guest)
    return client


@pytest.fixture
def admin_client(client, admin_user):
    client.force_login(admin_user)
    return client


@pytest.fixture
def admin_client_su(client, make_user):
    """Client logged in as a superuser, for Django admin pages."""
    client.force_login(make_user("root", is_superuser=True, is_staff=True))
    return client


@pytest.fixture(autouse=True)
def fake_sheet():
    """A fresh in-memory app tab for every test (SHEET_BACKEND = "fake")."""
    from sync.fake_sheet import reset_shared_worksheet

    return reset_shared_worksheet()
