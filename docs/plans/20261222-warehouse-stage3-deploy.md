# Warehouse stage 3: item types, backups and the final host

## Overview
- Third of three stages (D-15); starts after stage 2.
- Puts the app on a server the customer can reach over HTTPS, with backups and CI, connects it to the customer's
  real spreadsheet, and imports item types from the customer's codes-without-prefix tab (R-8).
- ⚠️ Changed by D-18: the app is already deployed with CI and automatic deploy in stage 1 (Tasks 7–8). This stage
  keeps item types, backups, a domain with HTTPS and the move to the final host; Tasks 2–5 below are reduced to what
  stage 1 did not cover and are refined at the start of the stage.

## Context (from discovery)
- Built on stages 1 and 2: docker compose with `web`, `worker`, `worker-sheet`, `beat`, `db`, `redis`.
- The customer's types tab does not exist yet (R-8); its layout must be confirmed before `import_types`.
- Dependencies added: gunicorn, whitenoise.

## Development Approach
- **testing approach**: Regular (code first, then tests in the same task)
- complete each task fully before moving to the next; small, focused changes
- **CRITICAL: every task MUST include new/updated tests** for code changes in that task, success and error cases
- **CRITICAL: all tests must pass before starting next task** - no exceptions
- **CRITICAL: update this plan file when scope changes during implementation**
- server addresses, ids and keys stay out of the repo (GitHub secrets / server `.env`)

## Testing Strategy
- pytest-django as before; CI runs the suite on every push.
- Deploy checks are manual (Post-Completion).

## Progress Tracking
- mark completed items with `[x]` immediately when done
- add newly discovered tasks with ➕ prefix; blockers with ⚠️ prefix
- update the plan if implementation deviates from scope

## Solution Overview
- Production compose file next to the dev one: gunicorn behind a reverse proxy with HTTPS, static files via
  whitenoise, Postgres with a volume and daily `pg_dump`, Redis, both Celery workers and beat.
- GitHub Actions: tests and ruff on push; deploy job added once the host is chosen.
- Item types: `import_types` reads the customer's tab, creates `ItemType` and links items whose code contains the type
  code; unmatched items are reported for manual linking.

## Technical Details
- Production settings: `DEBUG=False`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, secure cookies, HSTS, from env.
- Backups: daily `pg_dump` to a volume outside the DB volume, keep 14 days; restore steps in the README.
- `import_types`: input layout confirmed with the customer first; matching on normalised codes; `--dry-run` and a
  report as in `import_2026`. Type changes push affected items to the sheet through stage 2 signals.

## What Goes Where
- **Implementation Steps**: settings, compose, CI, commands, tests, docs.
- **Post-Completion**: server setup, DNS, sharing the real sheet, first import on production, handover.

## Implementation Steps

### Task 1: Decide hosting
- [ ] questionnaire to the owner: host (personal VPS / other), domain, HTTPS method, deploy method
- [ ] record the answers as decisions in the research file and refine Tasks 3 and 5 of this plan

### Task 2: Production settings

**Files:**
- Modify: `config/settings.py`, `pyproject.toml`, `Dockerfile`
- Create: `tests/test_prod_settings.py`

- [ ] production flags from env; gunicorn entrypoint; whitenoise for static files
- [ ] write tests: production settings load with required env and fail clearly without `SECRET_KEY`/`ALLOWED_HOSTS`;
      `manage.py check --deploy` passes under production env
- [ ] run tests - must pass before next task

### Task 3: Production compose and backups

**Files:**
- Create: `docker-compose.prod.yml`, `deploy/backup.sh`
- Modify: `README.md`

- [ ] compose for production: web (gunicorn), workers, beat, db, redis, reverse proxy with HTTPS (per Task 1)
- [ ] daily `pg_dump` with 14-day retention; documented restore
- [ ] smoke check: the stack starts locally with production settings and serves the login page
- [ ] run tests - must pass before next task

### Task 4: CI

**Files:**
- Create: `.github/workflows/ci.yml`

- [ ] GitHub Actions: Postgres and Redis services, `pytest`, `ruff check`, `ruff format --check` on push and PR
- [ ] the workflow passes on `main`

### Task 5: Deploy job

**Files:**
- Modify: `.github/workflows/ci.yml` or create `.github/workflows/deploy.yml` (per Task 1)

- [ ] deploy on push to `main` after CI passes; secrets in GitHub, not in the repo
- [ ] migrations run on deploy; failed deploy keeps the previous version running

### Task 6: Import item types

**Files:**
- Create: `inventory/management/commands/import_types.py`
- Modify: `inventory/importers.py`
- Create: `inventory/tests/test_import_types.py`

- [ ] `import_types` for the confirmed layout of the customer's tab; idempotent; `--dry-run`; report of unmatched items
- [ ] write tests: types created, items linked by normalised code, ambiguous match reported, re-run idempotent
- [ ] run tests - must pass before next task

### ➕ Task 6a: Switch from the working copy to the customer's original spreadsheet (D-20)
- [ ] agree the moment with the customer; reconcile the copy and resolve every open discrepancy first
- [ ] share the original with the service account; remove its id from `GOOGLE_SHEET_PROTECTED_IDS`,
      set `GOOGLE_SHEET_ID` to it (the copy's id may go into the protected list instead)
- [ ] `sheet_fill` creates and fills `App: items` in the original; the customer's own tabs are not touched
- [ ] reconcile shows no discrepancies; tell the customer which tab is now the live one

### Task 7: Verify acceptance criteria
- [ ] the app is reachable over HTTPS; login works; guest and admin roles behave as in stage 1
- [ ] sync and reconcile work against the customer's sheet
- [ ] R-8: search by type code finds items on all floors via `ItemType`
- [ ] a backup file appears and a restore into a scratch DB works
- [ ] CI green

### Task 8: [Final] Update documentation
- [ ] README: production deploy, backups and restore, `import_types`
- [ ] move this plan to `docs/plans/completed/`

## Post-Completion
*Informational, no checkboxes*
- Server setup and DNS; `.env` on the server with the real `GOOGLE_SHEET_ID` and key path.
- The customer shares the spreadsheet with the service account e-mail (editor).
- First production run: `import_2026` on a fresh export, `sheet_fill`, then `import_types`.
- Create the customer's admin account; hand over a short guide (search, editing, discrepancies, guests, photos on Drive).
