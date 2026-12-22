from django.apps import AppConfig


class SyncConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "sync"
    verbose_name = "Синхронизация с таблицей"

    def ready(self):
        from . import checks, signals  # noqa: F401  (registers the receivers and checks)
