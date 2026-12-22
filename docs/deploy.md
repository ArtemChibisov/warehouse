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
5. After the first deploy: `docker compose -f docker-compose.prod.yml exec web python manage.py createsuperuser`.

## Data import on the server

Copy the xlsx export to the server, run the import inside the web container, delete the file
(run these as separate commands: `exec` inside a piped script would swallow the lines after it):

```bash
docker compose -f docker-compose.prod.yml cp export.xlsx web:/tmp/export.xlsx
docker compose -f docker-compose.prod.yml exec web python manage.py import_2026 /tmp/export.xlsx --report /tmp/import.txt
docker compose -f docker-compose.prod.yml exec web rm /tmp/export.xlsx
```
