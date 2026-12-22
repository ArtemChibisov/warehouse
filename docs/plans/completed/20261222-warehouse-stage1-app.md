# Warehouse stage 1: the app without Google

## Overview
- First of three stages (D-15). Builds the Django app on Postgres: login, roles, guest management, item search,
  item card with a Drive photo, admin CRUD, and a one-time import of the customer's 2026 data from an xlsx export.
- Result: the app runs on the owner's VPS with automatic deploy on push to `main` (D-18, D-19) and holds the real
  535 items, so the customer can try it.
- No Google API calls in this stage. Stage 2 (`20261222-warehouse-stage2-sync.md`) adds the sheet sync;
  stage 3 (`20261222-warehouse-stage3-deploy.md`) imports item types, adds backups and moves to the final host.
- Research, facts and decisions: `docs/plans/research/warehouse-mvp/research.md` (F-n, Q-n, D-n).

## Context (from discovery)
- New project; the repo holds only `docs/`.
- Source data: the customer's spreadsheet (id in `GOOGLE_SHEET_ID`, not in the repo), tabs `Префиксы помещений 2026`,
  `Этаж 1 NB`, `Этаж 2 NB`, `Этаж 3 NB` (F-1 … F-8). For this stage it is read from an xlsx export file kept
  outside the repo.
- Data quirks: room given by header rows (F-3), dirty codes (F-6), `Количество` is a sequence number (F-7).
- Dependencies: Python 3.13 (uv), Django 5.2 LTS, PostgreSQL 17, Redis + Celery (wired now, used in stage 2),
  openpyxl (import), django-environ, pytest-django, ruff, docker compose.

## Development Approach
- **testing approach**: Regular (code first, then tests in the same task)
- complete each task fully before moving to the next; small, focused changes
- **CRITICAL: every task MUST include new/updated tests** for code changes in that task, success and error cases
- **CRITICAL: all tests must pass before starting next task** - no exceptions
- **CRITICAL: update this plan file when scope changes during implementation**
- no customer data in the repo: test fixtures are small synthetic extracts that reproduce the quirks

## Testing Strategy
- pytest-django against a real Postgres from docker compose (search and import rely on Postgres; no SQLite).
- Views are covered with the Django test client. No e2e tests in the MVP.

## Progress Tracking
- mark completed items with `[x]` immediately when done
- add newly discovered tasks with ➕ prefix; blockers with ⚠️ prefix
- update the plan if implementation deviates from scope

## Solution Overview
- Apps: `accounts` (groups, guest management), `inventory` (models, codes, search, CRUD, import).
- Models (D-1, D-12): `Room` (name, prefix, floor), `ItemType` (code without prefix, name), `Item` (inventory code,
  type, room, description, photo URL). `ItemType` stays empty until stage 3 imports the customer's types tab;
  `Item.item_type` is nullable.
- Every write path stores normalised codes (model `save()`), and search normalises the query the same way, so a
  Cyrillic `11А` finds `11A`.
- Roles (D-5, D-16): group `guest` can view; group `warehouse_admin` can edit items and manage guest accounts.
  Login is required on every page.
- UI (D-11): Django templates + HTMX for live search. Django admin stays as a superuser tool.

## Technical Details

### Data model (`inventory`)
- `Room`: `name` (unique), `prefix` (unique, normalised, e.g. `TCH-NB`), `floor` (small int, nullable).
- `ItemType`: `code` (unique, normalised, e.g. `CH-YLW`), `name`.
- `Item`: `inventory_code` (unique, normalised), `item_type` (FK, nullable), `room` (FK, nullable), `description`,
  `photo_url` (blank allowed), `created_at`, `updated_at`. Stage 2 adds `sheet_dirty`.

### Code normalisation (`inventory/codes.py`, F-6)
- trim; Cyrillic look-alikes → Latin (`А→A`, `В→B`, `С→C`, `Е→E`, `Н→H`, `К→K`, `М→M`, `О→O`, `Р→P`, `Т→T`,
  `Х→X`, `У→Y`) except series that are Cyrillic by design (`ОГ-n`, fire extinguishers, kept as is); upper-case;
  collapse spaces around `-`; drop trailing `...`; `+ - 1` → `+-1`.

### Photos (D-6, F-14)
- `photo_url` accepts Drive links (`/file/d/<id>/…`, `open?id=<id>`, `uc?id=<id>`); `inventory/drive.py` extracts the
  id and builds a direct-image URL. Which URL form renders reliably is checked by hand in Task 5 with a test photo
  shared "anyone with the link" (`drive.google.com/thumbnail?id=…&sz=w1000`, `lh3.googleusercontent.com/d/…`).
  No API access is needed for this.

### Settings and secrets
- `django-environ`, `.env` (git-ignored): `DATABASE_URL`, `REDIS_URL`, `SECRET_KEY`, `TIME_ZONE`; `.env.example`
  committed. No ids or keys in the repo.

## What Goes Where
- **Implementation Steps**: code, migrations, tests, docker compose, docs in this repo.
- **Post-Completion**: running the import on the real export, showing the app to the customer.

## Implementation Steps

### Task 1: Project skeleton and local infrastructure

**Files:**
- Create: `pyproject.toml`, `uv.lock`, `manage.py`, `config/__init__.py`, `config/settings.py`,
  `config/settings_test.py`, `config/urls.py`, `config/wsgi.py`, `config/celery.py`
- Create: `docker-compose.yml`, `Dockerfile`, `.dockerignore`, `.env.example`, `.gitignore`, `.gitattributes`,
  `README.md`
- Create: `tests/test_smoke.py`

- [x] Django 5.2 project `config`; dependencies managed by uv in `pyproject.toml` (django, psycopg[binary],
      django-environ, celery[redis], openpyxl; dev group: pytest, pytest-django, ruff), `uv.lock` committed
- [x] `docker-compose.yml`: `db` (postgres:17, host port 55432), `redis` (host port 56379), `web`, `worker`;
      the image installs dependencies with `uv sync --frozen` into `/opt/venv`
- [x] settings from env; `ru` locale; `LOGIN_URL`; Celery app; `config/settings_test.py` runs tasks eagerly
- [x] `.gitattributes` with `* text=auto eol=lf`; `.gitignore` and `.dockerignore` keep `.env`, keys and xlsx out
- [x] write smoke tests: settings load, DB reachable, an eager Celery task runs
- [x] run tests - must pass before next task
- ➕ checked by hand: `/admin/login/` answers 200; the worker runs `config.celery.ping` from the broker

### Task 2: Inventory models

**Files:**
- Create: `inventory/` app (`models.py`, `admin.py`, `apps.py`, migrations)
- Create: `inventory/tests/test_models.py`

- [x] `Room`, `ItemType`, `Item` as in Technical Details; unique constraints on codes
- [x] register them in Django admin with search fields
- [x] write tests: uniqueness, nullable FKs, `__str__`, ordering
- [x] run tests - must pass before next task
- ➕ `Room` and `ItemType` use `on_delete=PROTECT`: a room or type with items cannot be deleted by accident

### Task 3: Code normalisation

**Files:**
- Create: `inventory/codes.py`
- Modify: `inventory/models.py`
- Create: `inventory/tests/test_codes.py`

- [x] `normalize_code(raw) -> str` per the rules above
- [x] `split_code(code, room_prefixes) -> (room_prefix | None, rest)` for the import
- [x] normalise codes in `Room`/`ItemType`/`Item` `save()`
- [x] write tests with the real shapes from F-6 (`11А-NB-FL2-…`, ` IT3-NB-DK-GR-20`, `TCH-NB-CH-YLW-4...`,
      `TCH-NB-WBDBL+ - 1`, `BС-GR`, `ОГ-12`)
- [x] write tests for empty/whitespace input and already-normal codes
- [x] run tests - must pass before next task
- ➕ look-alike Cyrillic is replaced only when the code has no other Cyrillic letters, so `ОГ-12` stays
- ➕ checked on all 535 real codes: 121 change, no two codes collapse into one (research F-16)

### Task 4: Roles, login and guest management

**Files:**
- Create: `accounts/` app (`apps.py`, `views.py`, `forms.py`, `urls.py`, migration creating groups)
- Create: `templates/base.html`, `templates/registration/login.html`, `templates/accounts/user_list.html`,
  `templates/accounts/user_form.html`
- Modify: `config/settings.py`, `config/urls.py`
- Create: `accounts/tests/test_roles.py`, `accounts/tests/test_user_management.py`, `conftest.py` (user fixtures)
- Create: `accounts/roles.py`, `accounts/context_processors.py`, `templates/home.html` (placeholder until Task 5)

- [x] data migration: groups `guest` (view items) and `warehouse_admin` (add/change/delete items, manage guests)
- [x] login/logout with Django auth views; `LoginRequiredMiddleware` on every page
- [x] `is_warehouse_admin(user)` helper for views and templates
- [x] guest management pages for admins (D-16): list guests, create guest (username + password), reset password,
      deactivate/activate; admins cannot create admins or touch superusers
- [x] write tests: anonymous redirected to login; guest gets 403 on edit and user pages; admin creates, resets,
      deactivates a guest; deactivated guest cannot log in; admin cannot edit another admin
- [x] run tests - must pass before next task
- ➕ "manage guests" is a custom permission `auth.manage_guests`, granted to `warehouse_admin`
- ➕ only `/login/` and `/logout/` from Django auth are exposed (no e-mail password reset)
- ➕ permission is checked before the user lookup: a guest gets 403, not 404, so ids cannot be probed
- ➕ minimal styling: Pico CSS from a CDN

### Task 5: Search, item card, admin CRUD and Drive photos

**Files:**
- Create: `inventory/views.py`, `inventory/forms.py`, `inventory/urls.py`, `inventory/drive.py`, `inventory/search.py`,
  `templates/inventory/_results.html` (HTMX partial)
- Delete: `templates/home.html` (search is the home page)
- Create: `templates/inventory/search.html`, `item_detail.html`, `item_form.html`, `item_confirm_delete.html`
- Create: `inventory/tests/test_views.py`, `inventory/tests/test_drive.py`

- [x] search page: one box matching the normalised query against `inventory_code`, `item_type.code`,
      `item_type.name`, `description`, `room.name`, `room.prefix`; filters by room and floor; paginated; HTMX results
- [x] item card: photo, type, room, floor; edit/delete buttons only for admins
- [x] create/update/delete views for admins; `ItemForm` rejects non-Drive photo links
- [x] `drive.py`: `extract_file_id(url)`, `image_url(file_id)` (default form `drive.google.com/thumbnail?id=…&sz=w1000`)
- [ ] ⚠️ check the URL form by hand with a real photo shared "anyone with the link" — moved to stage 2 (owner, 2026-12-22)
- [x] write tests: search by type part of the code returns items from several rooms (R-8), Cyrillic query, empty
      result, CRUD permissions, form errors
- [x] write tests for `extract_file_id` (each link form, invalid URL) and `image_url`
- [x] run tests - must pass before next task
- ➕ search: every word must match some field; code fields compared normalised, text fields as typed
- ➕ `ItemForm.clean_inventory_code` normalises before the unique check, so a Cyrillic duplicate is a form error,
  not a database error on save

### Task 6: One-time import of the 2026 data from xlsx

**Files:**
- Create: `inventory/importers.py`, `inventory/management/commands/import_2026.py`
- Create: `inventory/tests/test_import.py` (the synthetic workbook is built in the test, nothing committed)

- [x] `import_2026 <path.xlsx>`: `Префиксы помещений 2026` → `Room`; floor tabs → `Item`, room from the nearest
      header above (F-3, including an item on the header row), floor from the tab name, description from `Описание`;
      `Количество` ignored (F-7)
- [x] idempotent (re-run updates by `inventory_code`), `--dry-run`, report file (outside the repo by default) listing
      changed codes, unknown rooms and skipped rows
- [x] write tests: header rows, dirty codes, unknown room, re-run does not duplicate, dry-run writes nothing
- [x] run tests - must pass before next task
- ➕ dry run on the real export: 28 rooms, 535 items, 0 unknown room headers, 41 rows without a code (F-17)

### Task 7: Production stack

**Files:**
- Create: `docker-compose.prod.yml`, `deploy/Caddyfile`
- Modify: `Dockerfile` (no dev dependencies in production), `pyproject.toml` (gunicorn), `config/settings.py`,
  `docker-compose.yml`, `.env.example`
- Create: `tests/test_prod_settings.py`

- [x] `docker-compose.prod.yml`: `db`, `redis`, `web` (migrate, collectstatic, gunicorn 2 workers), `worker`
      (concurrency 1), `proxy` (Caddy on a host port from env, static files from a volume); memory limits (F-18);
      `restart: unless-stopped`; env from `.env.production` on the server
- [x] settings: `CSRF_TRUSTED_ORIGINS` from env; production runs with `DEBUG=False`
- [x] Dockerfile build arg: dev image installs the dev group, production image does not
- [x] write tests: settings fail clearly without `SECRET_KEY`; `manage.py check --deploy` has no errors besides the
      HTTPS ones (plain HTTP on a port until a domain exists)
- [x] smoke check: the production stack starts locally and serves `/login/` and `/static/`
- [x] run tests - must pass before next task
- ➕ local smoke of the production stack: all services up, ~245 MB in total, no dev packages in the image

### Task 8: CI and automatic deploy

**Files:**
- Create: `.github/workflows/ci.yml`, `.github/workflows/deploy.yml`, `docs/deploy.md`

- [x] CI on every push and PR: uv, Postgres service, `pytest`, `ruff check`, `ruff format --check`
- [x] deploy on push to `main` after CI: SSH as `warehouse`, `git reset --hard <checked sha>`,
      `docker compose -f docker-compose.prod.yml up -d --build`, recreate the proxy, healthcheck `/login/`;
      one deploy at a time; secrets `DEPLOY_*` in GitHub, nothing in the repo; the job runs only when the repo
      variable `DEPLOY_ENABLED=true`, so CI can be green before the server is ready
- [x] `docs/deploy.md`: one-time server setup (user, key, checkout, `.env.production`), no addresses or keys
- [x] owner's steps (see Post-Completion): port forward in the hoster's panel, `warehouse` user as root
- [x] first deploy green; the site answers on the external port
- [ ] superuser created on the server (owner)
- [x] import the real export on the server with `import_2026` (the xlsx is copied over SSH and deleted after)

- ➕ `docker compose exec -T` inside a `bash -s` heredoc reads the rest of the script as its stdin: run such
  steps as separate SSH commands (the first import run left the xlsx behind; removed by hand)

### Task 9: Verify acceptance criteria
- [x] R-1, R-2: login required; guest searches only; admin CRUD and guest management
- [ ] ⚠️ R-3: a Drive photo shows on the item card — moved to stage 2 (owner, 2026-12-22)
- [x] R-8 (partial, before types): searching `CH-YLW` finds chairs on all floors
- [x] import of the real export runs on the server; the report is reviewed
- [x] a push to `main` deploys automatically
- [x] full test suite: `docker compose run --rm web pytest`; `ruff check .`; `ruff format --check .`
- [x] revmux review of the whole stage (personal project: run from `~/.claude-personal`, codex allowed); fix
      agreed findings and re-run until clean
- ➕ revmux round 1 (comprehensive, 4/4 sources): 14 findings (3 major, 11 minor), all fixed in `d5d36a4`:
  compose `--env-file` for `WAREHOUSE_PORT`, HTMX history restore, re-import overwriting known values with
  None, code normalisation moved to model `clean()` (Django admin), fixed-point `normalize_code`, empty codes
  on import, invalid filter dropping the query, `.env.*` in `.dockerignore`, tests and runbook
- ➕ revmux round 2 (final, 2/2 sources): no findings

### Task 10: [Final] Update documentation
- [x] README: local start, env vars, `import_2026`, roles, deploy link
- [x] `AGENTS.md` with project conventions (English in repo, no customer data or ids, test fixtures synthetic);
      `CLAUDE.md` imports it
- [x] move this plan to `docs/plans/completed/`

## Post-Completion
*Informational, no checkboxes*
- Owner, before Task 8 can finish: add a port forward in the hoster's panel to the warehouse proxy port; as root
  create the `warehouse` user (docker group) and authorise its deploy key (commands in `docs/deploy.md`).
- Run `import_2026` on a fresh export of the customer's sheet; send her the list of normalised codes and unknown rooms.
- Give the customer the link and a guest or admin account; collect feedback before stage 2.
