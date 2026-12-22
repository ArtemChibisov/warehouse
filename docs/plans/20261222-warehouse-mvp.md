# Warehouse MVP: inventory search with Google Sheet sync

## Overview
- A Django web app for a school's furniture and equipment inventory. Today the inventory lives in a hand-made
  Google Sheet (535 items on three floor tabs for 2026). The app gives one searchable place with photos and keeps a
  flat copy of the data in the same spreadsheet so the customer can still work with it.
- Roles: guest (log in, search, view) and admin (create, update, delete items; review discrepancies; reconcile).
- DB → sheet is pushed automatically after each change; sheet → DB is applied only by the admin after a
  daily or on-demand comparison.
- Research, facts and decisions: `docs/plans/research/warehouse-mvp/research.md` (F-n, Q-n, D-n are cited below).

## Context (from discovery)
- New project; the folder `warehouse/` holds only `docs/`. No code yet.
- Source data: the customer's spreadsheet (id in `GOOGLE_SHEET_ID`, not in the repo), tabs `Префиксы помещений 2026`,
  `Этаж 1 NB`, `Этаж 2 NB`, `Этаж 3 NB` (F-1 … F-8). A tab with codes without room prefix is still being prepared by
  the customer (R-8).
- Data quirks the import must handle: room given by header rows (F-3), dirty codes (F-6), `Количество` is a sequence
  number, not a quantity (F-7).
- Dependencies: Python 3.13, Django 5.2 LTS, PostgreSQL 17, Redis, Celery, gspread + google-auth (service account),
  pytest-django, docker compose.

## Development Approach
- **testing approach**: Regular (code first, then tests in the same task)
- complete each task fully before moving to the next
- make small, focused changes
- **CRITICAL: every task MUST include new/updated tests** for code changes in that task
  - write unit tests for new functions/methods and for modified ones
  - add test cases for new code paths, both success and error scenarios
- **CRITICAL: all tests must pass before starting next task** - no exceptions
- **CRITICAL: update this plan file when scope changes during implementation**
- run tests after each change
- the Google Sheets client is never called from tests: tests use `FakeSheet` (Task 6)

## Testing Strategy
- **unit/integration tests**: pytest-django against a real Postgres from docker compose (the import and search rely on
  Postgres behaviour; SQLite is not used).
- Celery tasks run eagerly in tests (`CELERY_TASK_ALWAYS_EAGER`), with `FakeSheet` injected.
- **e2e tests**: none in the MVP; views are covered with the Django test client.

## Progress Tracking
- mark completed items with `[x]` immediately when done
- add newly discovered tasks with ➕ prefix
- document issues/blockers with ⚠️ prefix
- update plan if implementation deviates from original scope

## Solution Overview

```
 browser ──► Django (views, templates+HTMX) ──► Postgres
                     │ post_save/post_delete
                     ▼  (transaction.on_commit)
                Celery worker ──push item──► Google Sheet, tab "App: items"
                     ▲                              │
     Celery beat (daily) / "Reconcile" button ──────┘ read whole tab
                     │
                     ▼
         ReconcileRun + Discrepancy rows ──► admin page: accept sheet / push DB
```

- **Models**: `Room` (name, prefix, floor), `ItemType` (code without prefix, name), `Item` (inventory code, type,
  room, description, photo URL, sync state). D-1, D-12.
- **DB → sheet** (D-9): model signals schedule `push_item(item_id)` / `delete_item_row(item_id)` on commit. The task
  finds the row by `id` in column A of `App: items` and updates, appends or deletes it; Celery retries on Google
  errors. `Item.sheet_dirty` is set on save and cleared by a successful push, so reconcile can tell "push pending"
  from a real discrepancy (D-4).
- **Sheet → DB** (D-3, D-4): `reconcile()` reads the whole tab (one API call), compares with the DB by `id` and stores
  a `ReconcileRun` with `Discrepancy` rows: field changed, row only in sheet, item missing in sheet, invalid row.
  Admin resolves each: "take from sheet" (updates DB, which then pushes back the normalised row) or
  "push from DB" (overwrites the sheet row). Runs daily from Celery beat and from the button.
- **Admin notice** (R-6): a banner on every page for admins while the latest run has unresolved discrepancies.
- **Echo loop**: sheet writes come only from the service account; nothing listens to sheet edits (D-3), so there is
  no loop to break.
- **Why no Postgres trigger**: the owner chose signals over trigger + outbox (D-9). Accepted gap: item writes that
  bypass signals; app code must not use `QuerySet.update()`/bulk ops on `Item`, and reconcile is the safety net.

## Technical Details

### Data model (`inventory` app)
- `Room`: `name` (unique), `prefix` (unique, normalised, e.g. `TCH-NB`), `floor` (small int, nullable).
- `ItemType`: `code` (unique, normalised, e.g. `CH-YLW`), `name`.
- `Item`: `inventory_code` (unique, normalised), `item_type` (FK, nullable until the types tab exists),
  `room` (FK, nullable), `description`, `photo_url` (blank allowed), `sheet_dirty` (bool),
  `created_at`, `updated_at`.
- `ReconcileRun` (`sync` app): `started_at`, `finished_at`, `trigger` (`schedule` / `manual`), `status`
  (`running` / `ok` / `failed`), `error`.
- `Discrepancy`: `run` FK, `item` FK nullable, `sheet_row` (int), `kind` (`changed` / `sheet_only` / `db_only` /
  `invalid`), `field_diffs` (JSON: `{field: [db, sheet]}`), `sheet_values` (JSON), `resolution`
  (`open` / `took_sheet` / `pushed_db` / `dismissed`), `resolved_by`, `resolved_at`.

### Code normalisation (`inventory/codes.py`, F-6)
- trim; Cyrillic look-alikes → Latin (`А→A`, `В→B`, `С→C`, `Е→E`, `Н→H`, `К→K`, `М→M`, `О→O`, `Р→P`, `Т→T`,
  `Х→X`, `У→Y`) except in series that are Cyrillic by design (`ОГ-n`, fire extinguishers; kept as is);
  upper-case; collapse spaces around `-`; drop trailing `...`; `+ - 1` → `+-1`.
- The import report lists every code that changed, so the customer can check it.
- Search applies the same normalisation to the query, so typing `11А` in Cyrillic finds `11A`.

### Sheet tab `App: items` (D-2)
Columns, row 1 is the header and is checked on every read:
`id | inventory_code | type_code | type_name | room_prefix | room_name | floor | description | photo_url | updated_at`.
- Editable by the customer: `inventory_code`, `type_code`, `room_prefix`, `description`, `photo_url`.
  `type_name`, `room_name`, `floor` are derived; edits to them are ignored by reconcile.
- A row with empty `id` = new item added in the sheet → `sheet_only` discrepancy; "take from sheet" creates the item.
- Unknown `type_code` / `room_prefix` → `invalid` discrepancy with the reason.

### Photos (D-6, F-14)
- `photo_url` accepts Drive links (`/file/d/<id>/…`, `open?id=<id>`, `uc?id=<id>`); `drive.py` extracts the id;
  templates render the direct-image URL chosen in the Task 7 spike. A non-Drive URL is rejected by form validation.

### Settings and secrets
- `django-environ`, `.env` (git-ignored) with `DATABASE_URL`, `REDIS_URL`, `SECRET_KEY`, `GOOGLE_SHEET_ID`,
  `GOOGLE_SERVICE_ACCOUNT_FILE` (path to the JSON key, kept outside the repo), `SHEET_TAB=App: items`.
- `.env.example` is committed.

## What Goes Where
- **Implementation Steps**: everything inside the repo: code, migrations, tests, docker compose, docs.
- **Post-Completion**: Google Cloud project and service account, sharing the sheet, the customer's types tab,
  checking the import report with the customer, deployment.

## Implementation Steps

### Task 1: Project skeleton and local infrastructure

**Files:**
- Create: `pyproject.toml`, `manage.py`, `config/settings.py`, `config/urls.py`, `config/wsgi.py`, `config/celery.py`,
  `config/__init__.py`
- Create: `docker-compose.yml`, `Dockerfile`, `.env.example`, `.gitignore`, `README.md`
- Create: `tests/test_smoke.py`, `conftest.py`

- [ ] `git init`; confirm the personal identity comes from `includeIf` (`git config user.email`)
- [ ] create the Django 5.2 project `config` with dependencies in `pyproject.toml` (django, psycopg[binary],
      django-environ, celery[redis], gspread, google-auth, pytest-django, ruff)
- [ ] `docker-compose.yml`: `db` (postgres:17, host port 55432), `redis`, `web`, `worker`, `beat`
- [ ] settings from env (`django-environ`), `ru` locale and `Europe/...` time zone from env, `LOGIN_URL`
- [ ] Celery app in `config/celery.py`, eager mode in test settings
- [ ] write smoke tests: settings load, DB reachable, Celery eager task runs
- [ ] run tests - must pass before next task

### Task 2: Inventory models

**Files:**
- Create: `inventory/` app (`models.py`, `admin.py`, `apps.py`, migrations)
- Create: `inventory/tests/test_models.py`

- [ ] `Room`, `ItemType`, `Item` as in Technical Details; unique constraints on codes
- [ ] register all three in Django admin with search fields
- [ ] write tests: uniqueness, nullable FKs, `__str__`, ordering
- [ ] run tests - must pass before next task

### Task 3: Code normalisation

**Files:**
- Create: `inventory/codes.py`
- Create: `inventory/tests/test_codes.py`

- [ ] `normalize_code(raw) -> str` per the rules in Technical Details
- [ ] `split_code(code, room_prefixes) -> (room_prefix | None, rest)` for the import
- [ ] call `normalize_code` in `Item`/`Room`/`ItemType` `clean()`/`save()` so every write path stores normal codes
- [ ] write tests with the real cases from F-6 (`11А-NB-FL2-…`, ` IT3-NB-DK-GR-20`, `TCH-NB-CH-YLW-4...`,
      `TCH-NB-WBDBL+ - 1`, `BС-GR`, `ОГ-12`)
- [ ] write tests for empty/whitespace input and already-normal codes
- [ ] run tests - must pass before next task

### Task 4: Roles and authentication

**Files:**
- Create: `accounts/` app (`apps.py`, migration creating groups), `templates/registration/login.html`,
  `templates/base.html`
- Modify: `config/settings.py`, `config/urls.py`
- Create: `accounts/tests/test_roles.py`

- [ ] data migration: groups `guest` (view items) and `warehouse_admin` (add/change/delete items, resolve
      discrepancies via custom permission `sync.resolve_discrepancy`)
- [ ] Django auth login/logout views; every app view requires login (`LoginRequiredMiddleware`, Django 5.1+)
- [ ] helper `is_warehouse_admin(user)` for templates and views
- [ ] write tests: anonymous redirected to login; guest can view, gets 403 on edit URLs; admin allowed
- [ ] run tests - must pass before next task

### Task 5: Search, item card and admin CRUD pages

**Files:**
- Create: `inventory/views.py`, `inventory/forms.py`, `inventory/urls.py`, `inventory/drive.py`
- Create: `templates/inventory/search.html`, `item_detail.html`, `item_form.html`, `item_confirm_delete.html`
- Create: `inventory/tests/test_views.py`, `inventory/tests/test_drive.py`

- [ ] search page: one box, matches normalised query against `inventory_code`, `item_type.code`, `item_type.name`,
      `description`, `room.name`, `room.prefix`; filters by room and floor; paginated; HTMX live results
- [ ] item card with photo (via `drive.py`), type, room, floor; edit/delete buttons only for admins
- [ ] create/update/delete views for admins; `ItemForm` validates the Drive link
- [ ] `drive.py`: `extract_file_id(url)` and `image_url(file_id)` (URL form fixed after Task 7 spike)
- [ ] write tests: search by type code returns items from several rooms (R-8), Cyrillic query, empty result,
      permissions on CRUD, form errors
- [ ] write tests for `extract_file_id` (each link form, invalid URL)
- [ ] run tests - must pass before next task

### Task 6: Sheet client interface and fake

**Files:**
- Create: `sync/` app (`apps.py`), `sync/sheet.py`, `sync/fake_sheet.py`
- Create: `sync/tests/test_sheet_rows.py`

- [ ] `SheetRow` dataclass for the `App: items` columns; `item_to_row(item)` and `row_to_values(row)`
- [ ] `SheetClient` protocol: `read_all() -> list[SheetRow with row number]`, `upsert(row)`, `delete(item_id)`,
      `ensure_header()`
- [ ] `GspreadSheetClient` (service account, tab from settings; header check raises a clear error on mismatch)
- [ ] `FakeSheet` in-memory implementation for tests; `get_sheet_client()` returns it under test settings
- [ ] write tests: row mapping both ways, header mismatch error, `FakeSheet` upsert/delete by id
- [ ] run tests - must pass before next task

### Task 7: Spike: Google access and Drive photo URL

**Files:**
- Create: `docs/google-setup.md`
- Modify: `inventory/drive.py`

- [ ] create a test spreadsheet and Drive folder on the personal account; service account with Sheets API enabled
- [ ] check `GspreadSheetClient` against the test sheet manually (`manage.py shell`)
- [ ] check which direct-image URL renders a Drive photo shared "anyone with the link" in `<img>`
      (`drive.google.com/thumbnail?id=…&sz=w1000`, `lh3.googleusercontent.com/d/…`); fix it in `drive.py`
- [ ] write the setup steps (service account, sharing the sheet, photo sharing) in `docs/google-setup.md`
- [ ] update `inventory/tests/test_drive.py` for the chosen URL form; run tests - must pass before next task

### Task 8: Push DB changes to the sheet

**Files:**
- Create: `sync/tasks.py`, `sync/signals.py`
- Modify: `sync/apps.py`, `inventory/models.py`
- Create: `sync/tests/test_push.py`

- [ ] `post_save` on `Item` sets `sheet_dirty` and schedules `push_item.delay(id)` via `transaction.on_commit`;
      `post_delete` schedules `delete_item_row.delay(id)`; changes to `Room`/`ItemType` push their items
- [ ] `push_item`: upsert row, clear `sheet_dirty` with `Item.objects.filter(pk=…, updated_at=…)` guard (a newer
      edit keeps the flag); `autoretry_for` Google/network errors with backoff, max retries
- [ ] the flag update must not trigger another push (update without signals, documented exception to D-9)
- [ ] write tests with `FakeSheet`: create/update/delete reach the sheet, rollback sends nothing, Google error leaves
      `sheet_dirty=True`, concurrent edit keeps the flag
- [ ] run tests - must pass before next task

### Task 9: Reconcile engine

**Files:**
- Create: `sync/models.py` (+ migration), `sync/reconcile.py`
- Modify: `sync/tasks.py`, `sync/admin.py`
- Create: `sync/tests/test_reconcile.py`

- [ ] `ReconcileRun`, `Discrepancy` models
- [ ] `reconcile(trigger)`: read tab, compare by `id` on editable columns after normalisation; produce `changed`,
      `sheet_only`, `db_only`, `invalid`; items with `sheet_dirty` are reported as pending, not as discrepancies
- [ ] a new run closes nothing by itself: open discrepancies of older runs are marked superseded
- [ ] `run_reconcile` Celery task; failure stores `status=failed` and the error text
- [ ] write tests: each discrepancy kind, identical data gives zero rows, normalised-equal values are not a diff,
      derived-column edits ignored, header mismatch fails the run
- [ ] run tests - must pass before next task

### Task 10: Discrepancy resolution and admin notice

**Files:**
- Create: `sync/views.py`, `sync/urls.py`, `sync/context_processors.py`
- Create: `templates/sync/discrepancies.html`, `templates/sync/_banner.html`
- Modify: `config/settings.py`, `config/urls.py`, `templates/base.html`
- Create: `sync/tests/test_resolve.py`, `sync/tests/test_views.py`

- [ ] page with the latest run (time, trigger, status) and its open discrepancies, DB vs sheet side by side
- [ ] actions per row: "take from sheet" (update or create the item through the model, which pushes back),
      "push from DB" (`push_item`), "dismiss"; recorded with user and time
- [ ] "Reconcile now" button: starts `run_reconcile.delay("manual")`, page shows running state (HTMX poll)
- [ ] banner for admins while the latest run has open discrepancies or failed
- [ ] write tests: each action changes DB/`FakeSheet` as expected, guest gets 403, banner shown only to admins
- [ ] run tests - must pass before next task

### Task 11: Daily schedule

**Files:**
- Modify: `config/celery.py`, `config/settings.py`
- Create: `sync/tests/test_schedule.py`

- [ ] beat schedule: `run_reconcile("schedule")` daily at a time from env (default 03:00 local)
- [ ] write test: schedule entry present with the right task and args
- [ ] run tests - must pass before next task

### Task 12: One-time import of the 2026 data

**Files:**
- Create: `inventory/importers.py`, `inventory/management/commands/import_2026.py`,
  `inventory/management/commands/import_types.py`
- Create: `inventory/tests/test_import.py`, `inventory/tests/fixtures/` (small CSV extracts with the quirks)

- [ ] `import_2026`: read `Префиксы помещений 2026` → `Room`; floor tabs → `Item` with the room from the nearest
      header above (F-3, including the item on the header row) and floor from the tab name; description from
      `Описание`; `Количество` ignored (F-7)
- [ ] idempotent (re-run updates by `inventory_code`), `--dry-run`, report file with changed codes, unknown rooms
      and rows skipped
- [ ] `import_types`: read the customer's codes-without-prefix tab → `ItemType`, link items whose code contains the
      type code; report unmatched items (tab layout confirmed with the customer first)
- [ ] after import, a command option fills `App: items` in one batch write (not one push per item)
- [ ] write tests with fixtures: header rows, dirty codes, unknown room, re-run idempotency, dry-run writes nothing
- [ ] run tests - must pass before next task

### Task 13: Verify acceptance criteria
- [ ] R-1, R-2: login required; guest searches only; admin CRUD
- [ ] R-3: Drive photo shows on the item card
- [ ] R-5: edit in the app appears in `App: items`; edit in the sheet appears as a discrepancy, resolvable both ways
- [ ] R-6, R-7: scheduled and manual reconcile create runs; banner shown to admins
- [ ] R-8: search by type code finds items on all floors
- [ ] run full test suite: `docker compose run --rm web pytest`
- [ ] run `ruff check .` and `ruff format --check .`

### Task 14: [Final] Update documentation
- [ ] README: local start, env vars, import commands, how sync and reconcile work
- [ ] add `AGENTS.md` with project conventions found during the work
- [ ] move this plan to `docs/plans/completed/`

## Post-Completion
*Items requiring manual intervention or external systems - no checkboxes, informational only*

**Customer**
- Share the production spreadsheet with the service account e-mail (editor) and agree the `App: items` tab name.
- Get the codes-without-prefix tab and confirm its columns before running `import_types`.
- Review the import report (normalised codes, unknown rooms) with the customer.
- Tell the customer: photos go to a shared Drive folder ("anyone with the link"), the link goes into the item
  (answer to R-9).

**Manual verification**
- Edit a row in `App: items` by hand, press "Reconcile now", resolve both ways.
- Stop Redis or block Google, edit an item, restore: the push retries and the flag clears.

**Later plans**
- Deployment (server, domain, HTTPS, backups).
- Item status and written-off items (D-13); 2024 archive import if ever needed.
