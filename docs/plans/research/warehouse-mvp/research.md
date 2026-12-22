# Research: warehouse MVP (Django + Postgres + Google Sheet sync)

Status: in progress (2026-12-22). Source of requirements: the owner's brief in chat and the customer's
message with the spreadsheet link (id kept out of the repo, see `GOOGLE_SHEET_ID` in `.env`). The sheet was read from an
xlsx export taken on 2026-12-22; data samples below are quoted by tab name.

## Requirements (as given)

- R-1. Django web app with authentication.
- R-2. Roles: guest — can open the site and search; admin — create, update, delete and search items.
- R-3. Items have photos stored on Google Drive; the admin pastes a link and the app shows the photo.
- R-4. Database is PostgreSQL.
- R-5. Two-way sync: a change in Postgres updates the Google Sheet, and a change in the sheet updates Postgres.
  The owner asked for a "trigger" on the Postgres side.
- R-6. Once a day the app compares the sheet with the database; discrepancies are shown to the admin.
- R-7. A button lets the admin run the comparison (reconcile) on demand.
- R-8. (customer) A separate tab will hold codes without room prefixes, so an item type can be found regardless of
  the floor or class it is in.
- R-9. (customer) Photos are being taken, not all yet; the customer asks whether it makes sense to put them in the sheet.

## Facts

### Spreadsheet layout

- F-1. 11 tabs, none hidden: `Префиксы помещений 2026`, `Этаж 1 NB`, `Этаж 2 NB`, `Этаж 3 NB`, `Лист11` (empty),
  `Инвентар.`, `Инвентар. 2024`, `Коды и названия`, `Списанное`, `Компьютеры` (empty), `Прочая оргтехника`.
  The customer's "first 4 tabs" = the 2026 data: prefixes + three floor tabs.
- F-2. `Префиксы помещений 2026`: room name → prefix, 28 rooms (`Учительская` → `TCH-NB`, `Фойе 2 ЭТ` → `HALL2-NB`,
  classes `8А`, `9К` → `9С` …). Below the list it also holds a legend of item statuses ("на балансе",
  "Не на балансе", "часть на балансе…", notes about laminate/table tops) — free text, not linked to rows.
- F-3. Floor tabs have columns `Инвентарный №`, `Описание`, `Количество`; column A holds a **room header row**
  (e.g. `Учительская TCH-NB`) and the item rows under it leave column A empty. Room membership is positional:
  an item belongs to the nearest header above it. One tab (`Этаж 3 NB`) puts the first item on the header row.
- F-4. Item counts in the 2026 tabs: floor 1 — 45, floor 2 — 231, floor 3 — 259; 535 rows, 23 room headers.
  No duplicate codes. One row (`ОГ-12`) has no description.
- F-5. Code scheme 2026: `<room prefix>-<type code>-<n>`, e.g. `TCH-NB-TB-CRCL-1` (round table #1),
  `HALL2-NB-SF-SML-GR-2` (small grey sofa #2). Classrooms add a floor segment: `11А-NB-FL2-CH-YLW-24`.
  The type part (`TB-CRCL`, `CH-YLW`, `SF-SML-GR`) is what the customer calls "the code without prefix" (R-8).
- F-6. The codes are hand-typed and inconsistent: 160 of 535 do not match a clean pattern. Seen: Cyrillic letters
  that look Latin (`11А`, `BС-GR`, `8А` vs `8A`), leading spaces (` IT3-NB-DK-GR-20`), tails like `-4...` and
  `+ - 1`, no separator before the number (`ENTR-NB-TV1`), model names inside the code (`ASUS X1504V`,
  `PRINT-CANON660`), and a separate fire-extinguisher series without a room (`ОГ-1` … `ОГ-12`).
- F-7. `Количество` is not a quantity: in 130 of 265 filled rows it equals the item's own sequence number
  (`CH-YLW-1` → 1, `CH-YLW-2` → 2). Every row is one physical item.
- F-8. A naive "strip the room prefix" gives 113 distinct type codes, but some still carry the floor
  (`FL3-DK-BL`, `FL2-DK-GR`) — the same desk type gets different codes per floor. The dedicated tab from R-8 is
  therefore needed; it cannot be derived reliably.
- F-9. Older scheme (2024): `Инвентар.` / `Инвентар. 2024` — ~1 700 rows, codes like `ADM-SUP-1`, room in column A
  as headers. `Коды и названия` is the 2024 type catalogue: code with a class prefix (`00-SB-`, "first 2 red
  letters = class"), sample description, **photo**, size, total quantity, price, status, free-text note
  (`взнос от меня`, `Арендуем у …`). `Списанное` lists written-off items (code + description).
- F-10. Photos: 174 images are pasted over the cells (not in-cell `IMAGE()`, not links): 167 on `Коды и названия`
  column C (one photo per **type**), 11 on `Инвентар. 2024`. They make the file ~76 MB. The 2026 tabs have no photos
  and no links. There are no formulas worth noting (two `=23+48` style sums) and no hyperlinks.

### Platform facts (to confirm in a spike where marked)

- F-11. Postgres cannot call an HTTP API from a trigger without extensions (`http`, `pg_net`). A trigger can write
  into an outbox table and/or `pg_notify`; a worker process then calls the Sheets API.
- F-12. Edits made through the Sheets API do not fire Apps Script `onEdit`; only edits by a person in the UI do.
  This breaks the DB → sheet → DB echo loop for free. Simple `onEdit` triggers cannot make external requests;
  an installable trigger can (`UrlFetchApp`), authorised by the sheet owner.
- F-13. Sheets API access from a server: a Google Cloud service account, with the spreadsheet shared to its e-mail
  as editor. Default quota is 300 read and 300 write requests per minute per project — far above this load
  (~2 300 rows total, a few edits a day).
- F-14. A Drive "share" link (`drive.google.com/file/d/<id>/view`) is an HTML page, not an image. The file id has to be
  extracted and rendered through a direct-image URL, and the file must be shared "anyone with the link".
  Which URL form renders reliably in an `<img>` today needs a spike (`drive.google.com/thumbnail?id=…`,
  `lh3.googleusercontent.com/d/…`).
- F-15. Pasted-over-cell pictures (F-10) cannot be read through the Sheets API v4 at all; they are only reachable
  through the xlsx export. A one-time import can extract them; ongoing sync cannot.
- F-16. `normalize_code` over all 535 codes of the 2026 tabs (2026-12-22): 121 codes change, none collide after
  normalisation. Left as is on purpose: the `ОГ-n` series (Cyrillic by design) and 14 codes with a model name and a
  space inside (`IT3-NB-ASUS X1504V-n`) — to show the customer.
- F-17. Dry run of `import_2026` on the real export (2026-12-22): 28 rooms, 535 items, every room header matched,
  41 rows skipped because they have a description but no inventory code (air conditioners, wall clocks). Rooms with no
  items on the floor tabs: `Двор`, the three floor corridors, `Мастерская`. To show the customer.

## Questions

- Q-1. Data model unit: one row per physical item (inventory number) with a link to an item type, or only types
  with counts? (F-7 says the sheet is per item; F-9 has a per-type catalogue with photos.)
- Q-2. Which part of the sheet is synced? Syncing the hand-made floor tabs means parsing positional room headers and
  messy codes (F-3, F-6) and writing back into that layout. Alternative: the app owns one flat tab with fixed columns
  and an id column; the existing tabs are imported once.
- Q-3. Who is master on conflict (both sides changed the same item since the last sync)?
- Q-4. Sheet → DB path: real-time (Apps Script webhook to the app) or polling (worker reads the sheet every N minutes)?
- Q-5. Guest: anonymous visitor without login, or a shared guest account? R-1 says "with authentication".
- Q-6. Photos per type or per item? (F-10: today per type.)
- Q-7. Import scope: only the 2026 tabs, or also 2024 inventory, the type catalogue with prices and `Списанное`?
- Q-8. Hosting: the existing personal VPS or another server; domain and HTTPS. A real-time webhook (Q-4) needs a public
  HTTPS URL.
- Q-9. Room prefixes: a reference table (rooms, floors) editable by the admin, or text inside the code?
- Q-10. Item status (`на балансе` etc., F-2) and written-off items: needed in the MVP?

## Decisions

Answered by the owner on 2026-12-22.

- D-1 (Q-1). Two models: `Item` = one physical item (inventory number), `ItemType` = the type with the code without
  room prefix (R-8). Search by type code finds every item of that type on any floor.
- D-2 (Q-2). The app owns one flat tab in the customer's spreadsheet (working name `App: items`) with fixed columns and
  an `id` column. The existing tabs are imported once (D-7) and are not synced.
- D-3 (Q-4). Sheet → DB is never applied automatically. The daily check and the "reconcile" button compare the tab
  with the DB and list discrepancies; the admin decides per row.
- D-4 (Q-3). On any discrepancy the admin chooses: take the sheet value into the DB, or push the DB value to the sheet.
  An item with a DB change not yet pushed is shown as "push pending", not as a discrepancy.
- D-5 (Q-5). Login required for everyone. Guest accounts are created by the admin; no self sign-up, no anonymous access.
- D-6 (Q-6). Photo is per item: `Item.photo_url` holds a Google Drive link; the app renders it from the file id.
  Answer to the customer's R-9: photos go to Drive, not pasted into the sheet (F-10, F-15); the sheet gets the link.
- D-7 (Q-7). Import only the 2026 data: rooms from `Префиксы помещений 2026`, items from the three floor tabs, types
  from the customer's codes-without-prefix tab once it exists. 2024 tabs, the catalogue and `Списанное` stay in the
  sheet as an archive.
- D-8 (Q-8). Local only for now: docker compose for development. Deployment is a separate plan.
- D-9 (R-5, owner's choice over a Postgres trigger + outbox). DB → sheet goes through Django: `post_save` /
  `post_delete` signals schedule a Celery task on transaction commit; the task calls the Sheets API with retries.
  Accepted trade-off: writes that bypass model signals (`QuerySet.update`, bulk ops, raw SQL) are not pushed;
  the daily reconcile catches them. App code must not use those paths for items.
- D-10. Background work: Celery + Redis; Celery beat runs the daily reconcile.
- D-11. UI: own pages (Django templates, HTMX where it saves a reload) for search, item card, item CRUD,
  discrepancies and the reconcile button. Django admin stays as a superuser tool (users, groups, types, rooms).
- D-12 (Q-9). `Room` is a reference table (name, prefix, floor) filled by the import; edited in Django admin.
- D-13 (Q-10). Item status and written-off items are out of the MVP.
- D-14. Testing: regular approach (code, then tests in the same task), pytest-django; the Google client sits behind
  a small interface with a fake for tests.

Added on 2026-12-22 after a plan review with the owner:

- D-15. The work is split into three stages, one plan file each: stage 1 — the app without Google
  (`completed/20261222-warehouse-stage1-app.md`), stage 2 — sheet sync (`20261222-warehouse-stage2-sync.md`), stage 3 —
  deployment and item types (`20261222-warehouse-stage3-deploy.md`). D-8 holds for stages 1–2; stage 3 reopens Q-8.
- D-16. Admins manage guest accounts in the app (create, reset password, deactivate); they cannot create admins.
- D-17. All sheet writes go through one Celery queue served by one worker with concurrency 1, so two pushes of the
  same item cannot race and append duplicate rows. A push reads the item at run time; a missing item deletes its row.

Added on 2026-12-22 (owner's correction: deploy now, move later):

- D-18 (reopens D-8, Q-8). Deploy already in stage 1, on the owner's personal VPS (the same LXC as other personal
  projects, see the server notes outside the repo), later moved to another host. Automatic deploy on every push to
  `main` after CI passes, the same way as the owner's other personal project: GitHub Actions → SSH → `git reset` to the
  checked commit → `docker compose up -d --build`.
- D-19. Own Linux user `warehouse` (docker group, own deploy key) and own Caddy on a free host port; the hoster's panel
  forwards an external port to it. No shared proxy with other projects, so moving out later is a copy of the stack.
- F-18. The VPS has 2 CPUs and 2 GB RAM shared by three running stacks; about 1 GB is free (2026-12-22). The
  warehouse stack gets memory limits, 2 gunicorn workers and Celery concurrency 1.

Added on 2026-12-22 (owner):

- D-20. The customer's original spreadsheet must not change for now. Development, testing and the first period of
  use run on a **copy** of its current state, owned by the owner and shared with the service account; the switch to
  the original is a separate, later step (stage 3). The original is not shared with the service account until then.
  Its id goes into `GOOGLE_SHEET_PROTECTED_IDS` on every install: the client refuses to open it, reconcile fails,
  and `manage.py check` (run by `migrate` on deploy) fails if `GOOGLE_SHEET_ID` points at it.
