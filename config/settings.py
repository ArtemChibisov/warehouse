from pathlib import Path

import environ
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    TIME_ZONE=(str, "UTC"),
    CSRF_TRUSTED_ORIGINS=(list, []),
)
# Local development reads .env; production gets its variables from docker compose (env_file).
environ.Env.read_env(env.str("ENV_FILE", default=str(BASE_DIR / ".env")))

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")
# Needed behind the proxy on a non-standard port, e.g. http://<ip>:<port>.
CSRF_TRUSTED_ORIGINS = env("CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "inventory",
    "sync",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "accounts.context_processors.roles",
                "sync.context_processors.sync_banner",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {"default": env.db("DATABASE_URL")}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ru"
TIME_ZONE = env("TIME_ZONE")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "login"

# Google Sheet sync (stage 2). The key file lives outside the repository.
GOOGLE_SHEET_ID = env.str("GOOGLE_SHEET_ID", default="")
GOOGLE_SERVICE_ACCOUNT_FILE = env.str("GOOGLE_SERVICE_ACCOUNT_FILE", default="")
SHEET_TAB = env.str("SHEET_TAB", default="App: items")
# Spreadsheets the app must never open (D-20): the customer's original stays untouched while we
# work on a copy. Listing it here makes a wrong GOOGLE_SHEET_ID fail instead of writing to it.
GOOGLE_SHEET_PROTECTED_IDS = env.list("GOOGLE_SHEET_PROTECTED_IDS", default=[])
SHEET_BACKEND = env.str("SHEET_BACKEND", default="gspread")  # "fake" in tests
# Push item changes to the sheet. Off until the key and the sheet are set up; changes made meanwhile
# stay marked "not pushed" and go out with the next push_dirty_items.
SHEET_SYNC_ENABLED = env.bool("SHEET_SYNC_ENABLED", default=False)

CELERY_BROKER_URL = env("REDIS_URL")
CELERY_RESULT_BACKEND = env("REDIS_URL")
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ALWAYS_EAGER = False
# Every sheet write goes through one queue served by one single-process worker (D-17), so two
# pushes never race on "find the row, else append".
CELERY_TASK_ROUTES = {"sync.tasks.*": {"queue": "sheet"}}

# Daily reconcile (R-6) at RECONCILE_AT local time, only once sync is enabled.
RECONCILE_AT = env.str("RECONCILE_AT", default="03:00")
_reconcile_hour, _reconcile_minute = (int(part) for part in RECONCILE_AT.split(":"))
CELERY_BEAT_SCHEDULE = (
    {
        "daily-reconcile": {
            "task": "sync.tasks.run_reconcile",
            "schedule": crontab(hour=_reconcile_hour, minute=_reconcile_minute),
            "args": ("schedule",),
        }
    }
    if SHEET_SYNC_ENABLED
    else {}
)
