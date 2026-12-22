# Agent instructions

## Language
- Code, comments, docs, plans, commits, issues: English. UI strings and model verbose names: Russian.
- Talk to the owner in Russian.

## Public repository
- The repo is public. Never commit secrets, server addresses or ports, keys, the customer's spreadsheet id,
  exports of customer data, or people's names from that data. They live in `.env` / `.env.production` on
  the machine and in GitHub secrets; docs refer to them by variable name.
- Test fixtures are synthetic and built in the tests; never commit an xlsx export.

## Plans
- Work follows the stage plans in `docs/plans/` (`yyyymmdd-warehouse-stageN-*.md`); decisions D-n, facts F-n
  and questions Q-n live in `docs/plans/research/warehouse-mvp/research.md`. Mark checkboxes as work lands,
  add new items with ➕ and blockers with ⚠️; record a new decision as the next D-n.
- Finished plans move to `docs/plans/completed/`.

## Code conventions
- Inventory codes go through `inventory.codes.normalize_code`; models normalise their code field in
  `clean()` and `save()` via `NormalizedCodeMixin`, so every form (Django admin included) reports
  look-alike duplicates as form errors. Search normalises the query the same way.
- Do not write `Item` through `QuerySet.update()`, bulk operations or raw SQL: they skip `save()` and, from
  stage 2, the signals that push changes to the Google Sheet (D-9).
- Imports never overwrite a stored value with an unknown one (`None`).
- Permissions are checked before any object lookup (403, not 404, for users without the right).

## Running things
- Everything runs in Docker: `docker compose run --rm web pytest`, `ruff check .`, `ruff format --check .`.
  Dependencies via uv (`uv add`, then rebuild the image); `uv.lock` is committed.
- Every push to `main` deploys to production after CI. Production compose calls always need
  `--env-file .env.production` (`docs/deploy.md`).
- `docker compose exec` inside an `ssh ... bash -s` heredoc reads the rest of the script as its stdin:
  run such steps as separate commands.

## Sheet sync (stage 2)
- Sheet writes only through `sync.tasks` (the `sheet` queue, one worker process, D-17); never call the
  sheet client from a request. Item changes are queued after commit by `sync.signals`; use
  `bulk_changes()` for mass writes and `no_push()` when a resolution queues its own task.
- Tests never call Google: `SHEET_BACKEND = "fake"` runs the real client over `FakeWorksheet`, reset per test
  by the autouse `fake_sheet` fixture. Use `django_capture_on_commit_callbacks(execute=True)` to run pushes.

## Review
- revmux reads `.revmux/profile.md`; its archive `.revmux/tasks/` is local and git-ignored.
  Run a revmux review at the end of each stage before the next one starts.
