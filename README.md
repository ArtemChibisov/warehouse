# Warehouse

Inventory search for a school's furniture and equipment. A Google Sheet copy of the data comes in
stage 2; for now Postgres is the only store.
Plans and research: `docs/plans/` (decisions D-n and facts F-n in `docs/plans/research/warehouse-mvp/`).

## What it does

- Login on every page. Two roles, both Django groups created by a migration:
  - `guest`: search and view items;
  - `warehouse_admin`: create, edit and delete items, manage guest accounts (`/guests/`).
  Superusers manage rooms, item types and admins in Django admin (`/admin/`).
- Search (`/`): every word of the query must match a code, type, description or room. Codes are
  compared in normalised form, so a Cyrillic `11А` finds `11A`. Live results via HTMX.
- Item card with a photo from a Google Drive link (shared "anyone with the link").
- Inventory codes are stored in one canonical form (`inventory/codes.py`): trimmed, upper-case,
  trailing dots dropped, look-alike Cyrillic letters replaced by Latin unless the code is Cyrillic by
  design (`ОГ-12`).

## Google Sheet sync

The app owns one flat tab (`App: items`, one row per item, `id` in column A) in the customer's
spreadsheet. Setup: [`docs/google-setup.md`](docs/google-setup.md).

- **App → sheet, automatic.** Saving or deleting an item queues a Celery task after the transaction
  commits; bulk changes (import, renaming a room or type) queue one batch push. All sheet writes run on
  the `sheet` queue in a single worker process, so they never race. Network and API errors are retried.
- **Sheet → app, never automatic.** A daily reconcile (Celery beat, `RECONCILE_AT`) and the
  "Сверить сейчас" button on `/sync/` compare the tab with the database. Each difference becomes a
  discrepancy the admin resolves: take the sheet value, push the database value, or dismiss. Items changed
  in the app but not pushed yet are shown as pending, not as discrepancies.
- First fill: `python manage.py sheet_fill`. Nothing is queued while `SHEET_SYNC_ENABLED` is off.

## Local start

```bash
cp .env.example .env          # set SECRET_KEY
docker compose up -d --build
docker compose run --rm web python manage.py migrate
docker compose run --rm web python manage.py createsuperuser
```

App: http://localhost:8000 (port from `WEB_PORT`). Postgres is published on `localhost:55432`,
Redis on `localhost:56379`.

## Environment

| variable | meaning |
|---|---|
| `SECRET_KEY` | Django secret key, required |
| `DEBUG` | `true` only for development |
| `ALLOWED_HOSTS` | comma-separated host names |
| `CSRF_TRUSTED_ORIGINS` | `http://<host>:<port>` when served on a non-standard port |
| `TIME_ZONE` | default `UTC` |
| `DATABASE_URL` | Postgres URL |
| `REDIS_URL` | Celery broker and results |

Production variables (`WAREHOUSE_PORT`, `POSTGRES_*`) are listed in `.env.example`.

## Importing the customer's 2026 tabs

```bash
docker compose run --rm -v /path/to/dir:/data:ro web \
  python manage.py import_2026 /data/export.xlsx --dry-run
```

Reads `Префиксы помещений 2026` and the `Этаж N NB` tabs of an xlsx export: rooms from the prefixes tab,
items under the nearest room header. Idempotent; `--dry-run` rolls back; a report lists normalised codes,
unknown room headers and skipped rows (default `import-reports/`, git-ignored). A re-run sets descriptions
and rooms again from the workbook but never overwrites a value with "unknown". Never commit the export.

## Local Python environment (IDE)

Dependencies are managed by [uv](https://docs.astral.sh/uv/): `uv sync` creates `.venv` from `uv.lock`.
Add a package with `uv add <name>` (or `uv add --dev <name>`) and rebuild the image.

## Checks

```bash
docker compose run --rm web pytest
docker compose run --rm web ruff check .
docker compose run --rm web ruff format --check .
```

CI runs the same on every push (`.github/workflows/ci.yml`).

## Deploy

Every push to `main` deploys after CI passes. Server setup, secrets and the import runbook:
[`docs/deploy.md`](docs/deploy.md).
