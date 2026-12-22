# Google setup for the sheet sync

The app writes to one tab of a Google spreadsheet as a service account. No ids or keys are kept in
this repository.

## Service account (once)

1. Google Cloud console, the owner's account: create a project (e.g. `warehouse`).
2. APIs & Services → Library → **Google Sheets API** → Enable. (Drive API is not needed.)
3. IAM & Admin → Service accounts → Create: name `warehouse-sheets`, no roles.
4. The account → Keys → Add key → JSON. Store the file outside git:
   - locally: `secrets/service-account.json` in the checkout (`secrets/` is git- and docker-ignored);
   - on the server: next to `.env.production`, mode 600, mounted read-only into the containers.

## Spreadsheet

Until the switch in stage 3 the app works on a **copy** of the customer's spreadsheet (D-20): File →
Make a copy, owned by the owner. Do not share the original with the service account, and list its id
in `GOOGLE_SHEET_PROTECTED_IDS` so a wrong `GOOGLE_SHEET_ID` fails instead of writing to it.

1. Share the working copy with the service account e-mail (`…@….iam.gserviceaccount.com`) as **Editor**.
2. Settings (`.env` / `.env.production`):

   ```
   GOOGLE_SHEET_ID=<id of the working copy>
   GOOGLE_SHEET_PROTECTED_IDS=<id of the customer's original>
   GOOGLE_SERVICE_ACCOUNT_FILE=/app/secrets/service-account.json
   SHEET_TAB=App: items
   SHEET_SYNC_ENABLED=true
   RECONCILE_AT=03:00
   ```

3. The tab is created on first use if missing. Fill it once with `python manage.py sheet_fill`
   (refuses a tab that already has rows unless `--force`).

## Photos

Upload photos to a Drive folder shared "anyone with the link" and paste the file's share link into the
item. The app turns it into a direct image URL (`inventory/drive.py`).
