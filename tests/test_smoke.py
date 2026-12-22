import pytest
from django.conf import settings
from django.db import connection

from config.celery import ping


def test_settings_load():
    assert settings.LANGUAGE_CODE == "ru"
    assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"
    assert settings.CELERY_TASK_ALWAYS_EAGER is True


@pytest.mark.django_db
def test_database_reachable():
    with connection.cursor() as cursor:
        cursor.execute("select 1")
        assert cursor.fetchone() == (1,)


def test_celery_task_runs_eagerly():
    assert ping.delay().get(timeout=5) == "pong"
