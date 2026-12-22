"""Roles are Django groups; their names are part of the data migration in this app."""

GUEST_GROUP = "guest"
ADMIN_GROUP = "warehouse_admin"

# Custom permission on auth.User: may create, reset and deactivate guest accounts.
MANAGE_GUESTS_PERM = "auth.manage_guests"


def is_warehouse_admin(user) -> bool:
    if not user.is_authenticated or not user.is_active:
        return False
    return user.is_superuser or user.groups.filter(name=ADMIN_GROUP).exists()
