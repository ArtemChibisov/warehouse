from django.contrib.auth.management import create_permissions
from django.db import migrations

GUEST_PERMS = [
    ("inventory", "view_item"),
    ("inventory", "view_room"),
    ("inventory", "view_itemtype"),
]
ADMIN_PERMS = GUEST_PERMS + [
    ("inventory", "add_item"),
    ("inventory", "change_item"),
    ("inventory", "delete_item"),
    ("auth", "manage_guests"),
]


def create_roles(apps, schema_editor):
    # Default model permissions are created by post_migrate, i.e. after this migration;
    # create them now so the groups can reference them.
    for app_config in apps.get_app_configs():
        app_config.models_module = True
        create_permissions(app_config, apps=apps, verbosity=0)
        app_config.models_module = None

    ContentType = apps.get_model("contenttypes", "ContentType")
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")

    user_ct = ContentType.objects.get(app_label="auth", model="user")
    Permission.objects.get_or_create(
        content_type=user_ct,
        codename="manage_guests",
        defaults={"name": "Can manage guest accounts"},
    )

    def perms(pairs):
        return [
            Permission.objects.get(content_type__app_label=app, codename=codename)
            for app, codename in pairs
        ]

    guest, _ = Group.objects.get_or_create(name="guest")
    guest.permissions.set(perms(GUEST_PERMS))
    admin, _ = Group.objects.get_or_create(name="warehouse_admin")
    admin.permissions.set(perms(ADMIN_PERMS))


def drop_roles(apps, schema_editor):
    apps.get_model("auth", "Group").objects.filter(name__in=["guest", "warehouse_admin"]).delete()
    apps.get_model("auth", "Permission").objects.filter(codename="manage_guests").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("inventory", "0001_initial"),
    ]

    operations = [migrations.RunPython(create_roles, drop_roles)]
