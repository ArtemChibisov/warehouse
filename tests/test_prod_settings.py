"""Production configuration checks, run in a subprocess with a clean environment."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PROD_ENV = {
    "ENV_FILE": "/nonexistent",  # do not pick up the developer's .env
    "DJANGO_SETTINGS_MODULE": "config.settings",
    "SECRET_KEY": "x" * 60 + "prod-like-secret-key-for-check-deploy",
    "DEBUG": "false",
    "ALLOWED_HOSTS": "example.org",
    "CSRF_TRUSTED_ORIGINS": "http://example.org:21532",
    "DATABASE_URL": "postgres://u:p@localhost:5432/db",
    "REDIS_URL": "redis://localhost:6379/0",
}


def run_manage(*args, env):
    base = {k: v for k, v in os.environ.items() if k in {"PATH", "HOME", "LANG"}}
    return subprocess.run(
        [sys.executable, "manage.py", *args],
        cwd=ROOT,
        env={**base, **env},
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_check_deploy_has_no_errors():
    result = run_manage("check", "--deploy", "--fail-level", "ERROR", env=PROD_ENV)
    assert result.returncode == 0, result.stderr
    # HTTPS-related warnings are expected while the site runs on plain HTTP; DEBUG must be off.
    assert "security.W018" not in result.stderr


def test_missing_secret_key_fails_clearly():
    env = {k: v for k, v in PROD_ENV.items() if k != "SECRET_KEY"}
    result = run_manage("check", env=env)
    assert result.returncode != 0
    assert "SECRET_KEY" in result.stderr
