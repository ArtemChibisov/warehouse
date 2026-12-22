# Deploy

Every push to `main` runs CI (`.github/workflows/ci.yml`) and then `.github/workflows/deploy.yml`:
SSH to the server as the `warehouse` user, `git reset --hard` to the checked commit,
`docker compose -f docker-compose.prod.yml up -d --build`, recreate the proxy, healthcheck `/login/`.
The deploy job runs only when the repository variable `DEPLOY_ENABLED` is `true`.

Addresses, ports and keys are not kept in this repository.

## One-time server setup

1. Hoster's panel: forward a free external port to the server's `WAREHOUSE_PORT` (default `8083`).
2. As root, create the user and authorise the deploy key (public part of the key whose private part is the
   `DEPLOY_SSH_KEY` secret):

   ```bash
   adduser --disabled-password --gecos "" warehouse
   usermod -aG docker warehouse
   install -d -m 700 -o warehouse -g warehouse /home/warehouse/.ssh
   echo "<deploy public key>" > /home/warehouse/.ssh/authorized_keys
   chown warehouse:warehouse /home/warehouse/.ssh/authorized_keys
   chmod 600 /home/warehouse/.ssh/authorized_keys
   ```

3. As `warehouse`: `git clone https://github.com/ArtemChibisov/warehouse.git ~/warehouse` and create
   `~/warehouse/.env.production` (mode 600) from the production block of `.env.example`:
   a new `SECRET_KEY`, `DEBUG=false`, `ALLOWED_HOSTS` with the server IP and `127.0.0.1`,
   `CSRF_TRUSTED_ORIGINS=http://<server-ip>:<external port>`, a random `POSTGRES_PASSWORD` used in `DATABASE_URL`.
4. GitHub: secrets `DEPLOY_HOST`, `DEPLOY_PORT` (SSH), `DEPLOY_USER=warehouse`,
   `DEPLOY_PATH=/home/warehouse/warehouse`, `DEPLOY_HEALTHCHECK_URL=http://127.0.0.1:<WAREHOUSE_PORT>/login/`,
   `DEPLOY_SSH_KEY`; variable `DEPLOY_ENABLED=true`.
5. Google sync (stage 2): put the service-account key at `~/warehouse/secrets/service-account.json`
   (mode 600; the directory is mounted read-only into the containers) and add the variables from
   `docs/google-setup.md` to `.env.production`.
6. After the first deploy, as `warehouse` in `~/warehouse`:
   `docker compose --env-file .env.production -f docker-compose.prod.yml exec web python manage.py createsuperuser`.

Every manual `docker compose` call needs `--env-file .env.production`: `${WAREHOUSE_PORT}` in the compose
file is interpolated from it, while the services' `env_file` only reaches the containers. A shorthand:

```bash
alias whprod='docker compose --env-file .env.production -f docker-compose.prod.yml'
```

## Data import on the server

`import_2026` is idempotent but a re-run is not free: item descriptions and rooms, and room prefixes and
floors, are set again from the workbook, so edits made in the app since the last run are replaced.
Values the workbook does not know (a floor for a room without items, a room for an item under an
unknown header) are kept. Check the report before and after.

Copy the export to the server, run the import, keep the report, delete every copy of the export.
Run the lines one by one: `exec` inside a piped script reads the rest of the script as its input.

```bash
cd ~/warehouse
C="docker compose --env-file .env.production -f docker-compose.prod.yml"
$C cp ~/export.xlsx web:/tmp/export.xlsx
$C exec web python manage.py import_2026 /tmp/export.xlsx --dry-run --report /tmp/import.txt
$C exec web python manage.py import_2026 /tmp/export.xlsx --report /tmp/import.txt
mkdir -p ~/import-reports && $C cp web:/tmp/import.txt ~/import-reports/import-$(date +%Y%m%d-%H%M).txt
$C exec web rm -f /tmp/export.xlsx /tmp/import.txt
rm -f ~/export.xlsx
```
