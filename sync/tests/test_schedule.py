import importlib
import os

from celery.schedules import crontab
from django.conf import settings


def load_schedule(**env) -> dict:
    """CELERY_BEAT_SCHEDULE as config.settings computes it under this environment.

    reload() mutates the one module object, so the value is copied before the environment and
    the module are restored.
    """
    saved = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        import config.settings as module

        return dict(importlib.reload(module).CELERY_BEAT_SCHEDULE)
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        importlib.reload(importlib.import_module("config.settings"))


def test_daily_reconcile_is_scheduled_when_sync_is_enabled():
    entry = load_schedule(SHEET_SYNC_ENABLED="true", RECONCILE_AT="04:30")["daily-reconcile"]
    assert entry["task"] == "sync.tasks.run_reconcile"
    assert entry["args"] == ("schedule",)
    assert entry["schedule"] == crontab(hour=4, minute=30)


def test_nothing_is_scheduled_while_sync_is_off():
    assert load_schedule(SHEET_SYNC_ENABLED="false") == {}


def test_schedule_uses_the_project_time_zone():
    assert settings.CELERY_TIMEZONE == settings.TIME_ZONE
