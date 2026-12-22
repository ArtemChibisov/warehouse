# Warehouse stage 2: Google Sheet sync

## Overview
- Second of three stages (D-15); starts after stage 1 is complete.
- The app owns a flat tab `App: items` in the customer's spreadsheet (D-2). Every item change in the app is pushed
  there automatically (D-9). Changes made in the sheet are never applied automatically: a daily comparison and a
  "Reconcile now" button list discrepancies, and the admin resolves each one (D-3, D-4).
- Covers R-5, R-6, R-7. Research: `docs/plans/research/warehouse-mvp/research.md`.

## Context (from discovery)
- Built on stage 1: `inventory` models, normalised codes, roles, Celery wired with Redis.
- Google access: service account with the Sheets API; the spreadsheet shared with its e-mail (F-13). Not tried yet,
  hence the spike first.
- Dependencies added: gspread, google-auth.

## Development Approach
- **testing approach**: Regular (code first, then tests in the same task)
- complete each task fully before moving to the next; small, focused changes
- **CRITICAL: every task MUST include new/updated tests** for code changes in that task, success and error cases
- **CRITICAL: all tests must pass before starting next task** - no exceptions
- **CRITICAL: update this plan file when scope changes during implementation**
- tests never call Google: they use `FakeSheet` (Task 2); the real client is checked by hand against a test sheet

## Testing Strategy
- pytest-django on Postgres; Celery eager in tests with `FakeSheet` injected.
- Manual checks against a personal test spreadsheet, never the customer's sheet, until stage 3.

## Progress Tracking
- mark completed items with `[x]` immediately when done
- add newly discovered tasks with ➕ prefix; blockers with ⚠️ prefix
- update the plan if implementation deviates from scope

## Solution Overview

```
 Item save/delete ──signal──► transaction.on_commit ──► Celery queue "sheet" (1 worker, concurrency 1)
                                                              │ push_item / delete_item_row
                                                              ▼
                                               Google Sheet, tab "App: items"
                                                              │ read whole tab
 Celery beat (daily) / "Reconcile now" ──► run_reconcile ◄────┘
                                               │
                                               ▼
                          ReconcileRun + Discrepancy ──► admin page: take from sheet / push from DB / dismiss
```

- **Push** (D-9): `post_save`/`post_delete` on `Item` schedule tasks on commit. The task reads the item's current
  state from the DB when it runs, so a retried old task never writes stale data; a missing item turns the push into a
  row delete. `Item.sheet_dirty` marks "changed, not pushed yet" so reconcile does not report it as a discrepancy.
- **No duplicate rows** (D-17): all sheet writes go through one Celery queue `sheet` served by one worker with
  concurrency 1, so two pushes of the same item never race on "find row, else append".
- **Reconcile**: one API read of the whole tab, compared with the DB by `id`. Kinds: `changed`, `sheet_only`
  (row without id or with an unknown id), `db_only` (item missing in the sheet), `invalid` (unknown room/type,
  bad code). Admin resolves each row; resolutions are recorded with user and time.
- **No echo loop**: only the service account writes to the sheet and nothing listens to sheet edits.
- **Accepted gap** (D-9): writes that bypass model signals (`QuerySet.update`, bulk ops, raw SQL) are not pushed;
  app code must not use them on `Item`; reconcile is the safety net. The one internal exception is clearing
  `sheet_dirty`, which must not trigger a push.

## Technical Details

### Tab `App: items` (D-2)
Header row, checked on every read:
`id | inventory_code | type_code | type_name | room_prefix | room_name | floor | description | photo_url | updated_at`.
- Editable by the customer: `inventory_code`, `type_code`, `room_prefix`, `description`, `photo_url`.
- Derived (edits ignored by reconcile): `type_name`, `room_name`, `floor`, `updated_at`.

### Models (`sync`)
- `Item.sheet_dirty` (bool, added to `inventory` by migration).
- `ReconcileRun`: `started_at`, `finished_at`, `trigger` (`schedule` / `manual`), `status` (`running` / `ok` /
  `failed`), `error`, counters per kind.
- `Discrepancy`: `run` FK, `item` FK nullable, `sheet_row`, `kind`, `field_diffs` (JSON `{field: [db, sheet]}`),
  `sheet_values` (JSON), `resolution` (`open` / `took_sheet` / `pushed_db` / `dismissed` / `superseded`),
  `resolved_by`, `resolved_at`.
- Custom permission `sync.resolve_discrepancy`, granted to `warehouse_admin` by data migration.

### Settings
- `.env`: `GOOGLE_SHEET_ID`, `GOOGLE_SERVICE_ACCOUNT_FILE` (path to the key, outside the repo), `SHEET_TAB`,
  `RECONCILE_AT` (default `03:00`).
- Celery: task route `sync.*` → queue `sheet`; compose service `worker-sheet` runs `-Q sheet -c 1`; `beat` service.

## What Goes Where
- **Implementation Steps**: code, tests, compose services, `docs/google-setup.md`.
- **Post-Completion**: sharing the customer's sheet with the service account happens in stage 3.

## Implementation Steps

### Task 1: Spike: Google Sheets access

- [ ] ➕ moved from stage 1: check by hand that a real Drive photo (shared "anyone with the link") renders
      through `inventory.drive.image_url`; change the URL form if not

**Files:**
- Create: `docs/google-setup.md`
- Create: `scripts/sheet_probe.py` (removed or kept as a dev tool at the end of the task)

- [ ] Google Cloud project on the personal account, Sheets API enabled, service account, JSON key outside the repo
- [ ] working copy of the customer's spreadsheet (File → Make a copy, owned by the owner, D-20) shared with the
      service account; probe reads, appends, updates and deletes a row in the app tab with gspread; the
      original is not shared and its id goes into `GOOGLE_SHEET_PROTECTED_IDS`
- [ ] note the behaviour that matters: header handling, row deletion shifting rows, error types on quota/permission
- [ ] write `docs/google-setup.md` (steps, no ids or keys)
- [ ] no automated tests in this task (spike); record findings in the research file as new facts

### Task 2: Sheet client interface and fake

**Files:**
- Create: `sync/` app (`apps.py`), `sync/sheet.py`, `sync/fake_sheet.py`
- Create: `sync/tests/test_sheet.py`
- Modify: `config/settings.py`, `config/settings_test.py`, `conftest.py`, `pyproject.toml` (gspread)

- [x] `SheetRow` dataclass; `item_to_row(item)`; parsing a row back with normalisation
- [x] client API: `read_all()`, `upsert(row)`, `delete(item_id)`, `ensure_header()`, `replace_all(rows)`
- [x] `GspreadSheetClient`; header mismatch raises `SheetHeaderError` (still to confirm against a real sheet in Task 1)
- [x] `FakeWorksheet`: in-memory stand-in for the gspread worksheet, so tests run the real client logic;
      `get_sheet_client()` uses it when `SHEET_BACKEND = "fake"` (test settings)
- [x] write tests: row mapping both ways, header mismatch, `FakeSheet` upsert/delete/replace_all
- [x] run tests - must pass before next task
- ➕ done before Task 1 while the owner sets up Google Cloud; Task 1 checks the client against a real sheet

### Task 3: Push item changes to the sheet

**Files:**
- Create: `sync/tasks.py`, `sync/signals.py`
- Modify: `sync/apps.py`, `inventory/models.py` (+ migration for `sheet_dirty`), `config/celery.py`,
  `docker-compose.yml`
- Create: `sync/tests/test_push.py`
- Modify: `inventory/importers.py` (bulk push), `sync/sheet.py` (`upsert_many`), `sync/fake_sheet.py`

- [x] signals set `sheet_dirty` and schedule `push_item` / `delete_item_row` via `transaction.on_commit`;
      `Room`/`ItemType` changes push their items
- [x] `push_item` reads the item at run time; missing item → delete row; clears `sheet_dirty` with an
      `updated_at` guard and without firing signals
- [x] route `sync.*` to queue `sheet`; compose service `worker-sheet` with `-c 1`; `autoretry_for` Google and
      network errors with backoff and a retry limit
- [x] write tests with `FakeSheet`: create/update/delete reach the sheet; rollback sends nothing; Google error keeps
      `sheet_dirty`; newer edit keeps the flag; item deleted before its push → row removed, no error
- [x] run tests - must pass before next task
- ➕ `sheet_version` / `sheet_pushed_version` instead of a bare `sheet_dirty` flag: a bulk mark (room rename)
  does not change `updated_at`, so an `updated_at` guard could clear the flag over a newer change;
  `Item.sheet_dirty` is a property comparing the two
- ➕ the version bump is a `QuerySet.update` in `post_save` (not a field set in `save()`): `update_or_create`
  saves with `update_fields`, which would drop a flag set on the instance
- ➕ `push_dirty_items`: one batch write for bulk changes (import, room or type rename) instead of a task per
  item, to stay far below the Sheets API quota
- ➕ `SHEET_SYNC_ENABLED` (default off): nothing is queued until Google access is set up; changes stay dirty
  and go out with the first `push_dirty_items`

### Task 4: Initial fill of the tab

**Files:**
- Create: `sync/management/commands/sheet_fill.py`
- Create: `sync/tests/test_fill.py`

- [x] `sheet_fill`: ensure header, write all items in one `replace_all` call, clear `sheet_dirty`;
      refuses to run when the tab already has data rows unless `--force`
- [x] write tests: empty tab filled, non-empty tab refused, `--force` replaces
- [x] run tests - must pass before next task
- ➕ an unexpected header is refused too (wrong `SHEET_TAB` would otherwise be wiped); `--force` overrides

### Task 5: Reconcile engine

**Files:**
- Create: `sync/models.py` (+ migrations, including the permission), `sync/reconcile.py`, `sync/admin.py`
- Modify: `sync/tasks.py`
- Create: `sync/tests/test_reconcile.py`

- [x] `ReconcileRun`, `Discrepancy`; data migration granting `sync.resolve_discrepancy` to `warehouse_admin`
- [x] `reconcile(trigger)`: compare editable columns after normalisation; produce the four kinds; items with
      `sheet_dirty` counted as pending, not as discrepancies; open discrepancies of older runs become `superseded`
- [x] `run_reconcile` task on queue `sheet`; failure stores `status=failed` with the error
- [x] write tests: each kind; identical data → zero rows; normalised-equal values are not a diff; derived columns
      ignored; header mismatch fails the run; pending items not reported
- [x] run tests - must pass before next task
- ➕ a row whose id is no longer in the database is `sheet_only` (item deleted, row left); a duplicate id,
  or a code another item has, is `invalid`; a failed run keeps the older open discrepancies

### Task 6: Discrepancy page, resolution and admin banner

**Files:**
- Create: `sync/views.py`, `sync/urls.py`, `sync/context_processors.py`, `sync/resolve.py`
- Create: `templates/sync/discrepancies.html`, `templates/sync/_banner.html`, `templates/sync/_status.html`
- Modify: `config/settings.py`, `config/urls.py`, `templates/base.html`
- Create: `sync/tests/test_resolve.py`, `sync/tests/test_views.py`

- [x] latest run (time, trigger, status, counters) and its open discrepancies, DB and sheet values side by side
- [x] actions: "take from sheet" (update or create the item through the model, which pushes back the normalised row),
      "push from DB", "dismiss"; recorded with user and time
- [x] "Reconcile now" starts `run_reconcile.delay("manual")`; the page polls the run status with HTMX
- [x] banner for admins while the latest run has open discrepancies or failed
- [x] write tests: each action changes DB/`FakeSheet` as expected; invalid row cannot be taken; guest gets 403;
      banner only for admins
- [x] run tests - must pass before next task
- ➕ every write from a sheet row goes through `ItemForm`, so sheet values get the app's validation
- ➕ "take from sheet" on a row without an id (or with a dead id) writes the new item into that same row
  (`adopt_sheet_row`, located again by id and code because rows shift); a plain push would append a second row
- ➕ "push from DB" on a sheet-only row removes it (`drop_sheet_row`); on `db_only`, "take from sheet" deletes the
  item; an invalid row without an item can only be dismissed
- ➕ actions that write to the sheet are refused while `SHEET_SYNC_ENABLED` is off

### Task 7: Daily schedule

**Files:**
- Modify: `config/celery.py`, `config/settings.py`, `docker-compose.yml`
- Create: `sync/tests/test_schedule.py`

- [x] `beat` service; schedule `run_reconcile("schedule")` daily at `RECONCILE_AT` in `TIME_ZONE`
- [x] write test: schedule entry with the right task, args and time
- [x] run tests - must pass before next task
- ➕ the schedule is empty while `SHEET_SYNC_ENABLED` is off, so an unconfigured install does not log a failed
  run every night
- ➕ one Celery worker serves both queues (`-Q celery,sheet -c 1`) instead of a separate `worker-sheet`: the
  default queue has no real tasks and the VPS had ~550 MB free with both (F-18)

### ➕ Task 7a: Guard the customer's original spreadsheet (D-20)

**Files:**
- Modify: `sync/sheet.py`, `config/settings.py`, `sync/apps.py`
- Create: `sync/checks.py`, `sync/tests/test_protected.py`

- [x] `GOOGLE_SHEET_PROTECTED_IDS`: the client refuses to open a listed spreadsheet (`ProtectedSheetError`,
      not retried), before any API call
- [x] system check `sync.E001` fails `manage.py check` / `migrate` when `GOOGLE_SHEET_ID` is protected
- [x] tests: client, push, reconcile and the check against a protected id; the copy is allowed
- [x] run tests - must pass before next task

### Task 8: Verify acceptance criteria
- [ ] R-5: an edit in the app appears in the test sheet; a hand edit in the sheet appears as a discrepancy and can be
      resolved both ways
- [ ] R-6: the scheduled run creates a `ReconcileRun`; the banner shows for admins
- [ ] R-7: the button runs a reconcile and the page updates
- [ ] with Redis stopped or Google blocked, an edit is retried later and the flag clears
- [ ] full test suite; `ruff check .`; `ruff format --check .`

### Task 9: [Final] Update documentation
- [ ] README: sync and reconcile, env vars, `sheet_fill`, the `worker-sheet` and `beat` services
- [ ] `AGENTS.md`: no `QuerySet.update()`/bulk ops on `Item` (D-9)
- [ ] move this plan to `docs/plans/completed/`

## Post-Completion
*Informational, no checkboxes*
- Agree with the customer the tab name `App: items` and which columns she will edit.
