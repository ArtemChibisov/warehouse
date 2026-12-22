# Project profile: warehouse

## What it is
- Small Django 5.2 app: inventory search for one school (~550 items, a handful of users). Postgres 17,
  Redis + Celery (wired, used from stage 2), Django templates + HTMX, docker compose.
- Roles: `guest` (log in, search, view) and `warehouse_admin` (item CRUD, manage guest accounts). Login is
  required on every page (`LoginRequiredMiddleware`).
- Deployed by GitHub Actions to one personal VPS (2 GB RAM shared with other stacks), plain HTTP on a forwarded
  port until a domain exists. Plans: `docs/plans/`, decisions D-n in `docs/plans/research/warehouse-mvp/research.md`.

## What a real failure looks like
- A guest can change data, see admin pages, or manage users; an admin can touch other admins or superusers.
- Data loss or silent corruption: import overwriting or dropping items, codes that collide after normalisation,
  a deploy that breaks the running site or wipes the database volume.
- Secrets or customer identifiers in the repository (it is **public**): keys, server addresses, the customer's
  spreadsheet id, people's names from customer data.
- A broken deploy pipeline (deploying an unchecked commit, two deploys racing).

## Blast radius and bar
- One customer, low traffic, no money involved. Report correctness, security and data-integrity defects.
  Skip style nits ruff already covers, micro-optimisations, and "enterprise" suggestions (caching layers,
  abstractions for one caller, extra services).

## Deliberate conventions (not defects)
- Code, comments and docs in English; UI strings and model verbose names in Russian.
- Codes are normalised in model `save()` and in forms (`inventory/codes.py`); look-alike Cyrillic is
  transliterated only when a code has no other Cyrillic letters (`ОГ-12` stays).
- `Item.item_type` and `Item.room` are nullable on purpose (types arrive in stage 3).
- Google Sheet sync is stage 2 and intentionally absent; Celery has only a `ping` task now.
- Pico CSS and HTMX from public CDNs; HTTP without TLS for now (HTTPS check-deploy warnings expected).
- No e2e tests; pytest-django against real Postgres; test fixtures are synthetic, never customer data.
- Dependencies via uv (`uv.lock` committed); production image without the dev group.
