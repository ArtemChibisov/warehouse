# Warehouse

Inventory search for a school's furniture and equipment. A Google Sheet copy of the data comes in
stage 2; for now Postgres is the only store.
Plans and research: `docs/plans/`.

## Local start

```bash
cp .env.example .env          # set SECRET_KEY
docker compose up -d --build
docker compose run --rm web python manage.py migrate
docker compose run --rm web python manage.py createsuperuser
```

App: http://localhost:8000 (port from `WEB_PORT`). Postgres is published on `localhost:55432`, Redis on `localhost:56379`.

## Local Python environment (IDE)

Dependencies are managed by [uv](https://docs.astral.sh/uv/): `uv sync` creates `.venv` from `uv.lock`.
Add a package with `uv add <name>` (or `uv add --dev <name>`) and rebuild the image.

## Checks

```bash
docker compose run --rm web pytest
docker compose run --rm web ruff check .
docker compose run --rm web ruff format --check .
```
