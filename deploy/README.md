# Deploy

Target: Debian 13 VPS, 2 cores, 4 GB RAM (spec 10).

| File | Purpose |
|---|---|
| `bootstrap.sh` | First install, run once as root (safe to repeat): Docker, Tailscale, firewall (Tailscale only), swap, unattended upgrades, `fah` user, clone to `/opt/fah`, `deploy/.env`, start. `START=no` and `ENV_FROM=FILE`: a new server that gets a restore first (`docs/operations.md` section 4) |
| `restore.sh` | Test restore into a scratch database, or a live restore (`docs/operations.md` section 4) |
| `docker-compose.yml` | `db` (PostgreSQL 17), `worker`, `api` (FastAPI), `caddy` (frontend, `/api` proxy, `/icons`) |
| `Dockerfile.backend` | One image for the worker and the API |
| `Dockerfile.caddy` | Builds the frontend (its files compressed by `precompress.mjs`) and Caddy with the login rate-limit module and our own `caddy-limits/` (connections and requests at once) |
| `docker-compose.public.yml` | Public-domain mode: publishes 80 and 443, Caddy's own certificate for `PUBLIC_DOMAIN` (see below) |
| `Caddyfile` | Security headers, rate limit on `/api/login`, static files |
| `env.example` | Every configuration variable; `bootstrap.sh` turns it into `deploy/.env` |

First install:

```bash
curl -fsSLO https://raw.githubusercontent.com/Kl1mt/forever-ah-eu-f/main/deploy/bootstrap.sh
sudo bash bootstrap.sh
```

During the install a Tailscale login URL appears; open it and approve the machine (or
pass `TS_AUTHKEY=tskey-...`). Before public SSH is closed the script asks you to test
`ssh root@<tailscale-ip>` from a second terminal. Afterwards, turn off key expiry for
`fah` in the Tailscale admin console. If you are ever locked out, use the VPS
provider's web console.

**Web app (P05).** HTTPS comes from Tailscale: `tailscale serve` terminates TLS for
`https://fah.<tailnet>.ts.net` and forwards to Caddy on `127.0.0.1:8080` (plain HTTP,
never published on another address). Once per tailnet, turn on MagicDNS and HTTPS
certificates in the Tailscale admin console (DNS page). `bootstrap.sh` runs
`tailscale serve --bg --https=443 http://127.0.0.1:8080`; the setting persists across
reboots (`tailscale serve status` shows it). No firewall port is opened. Set the admin's
first password with `fah set-password` (see below): `APP_PASSWORD_HASH` in `deploy/.env`
is read only while the admin account has no password (P09B); the account is named by
`ADMIN_USERNAME` (default `admin`). After that, passwords live in the database.

**Public domain (plain DNS, decided 2026-12-17).** To reach the app at a public name
instead of the tailnet name (spec 10 section 3). SSH stays on Tailscale.

1. Back up first: database and `deploy/.env` copied off the VPS, restore tested (P13).
2. DNS at your registrar: an **A record only** (no AAAA) for the name, e.g.
   `fah.example.eu`, to the VPS's public IPv4 address; TTL 300 during the move. Without
   AAAA every client reaches Caddy over IPv4, where Docker keeps the real client address
   the login lockout needs. Check: `dig +short fah.example.eu` shows the VPS address.
3. In `deploy/.env`: `PUBLIC_DOMAIN=fah.example.eu`, `APP_URL=https://fah.example.eu`,
   and a new `SESSION_SECRET` (`openssl rand -hex 32`; this logs everyone out).
4. Free port 443 from `tailscale serve` and open the web ports:
   `tailscale serve --https=443 off`, then `ufw allow 80,443/tcp` (Docker bypasses ufw
   for published ports anyway; the rule documents the intent).
5. Start Caddy with both compose files (every later `up` needs both too):
   `docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.public.yml up -d --build`
6. Check: `https://fah.example.eu` loads with a valid certificate, `http://` redirects
   to it, and `docker compose -f deploy/docker-compose.yml logs caddy` shows the
   certificate obtained. With the page open in a browser,
   `docker compose -f deploy/docker-compose.yml exec caddy netstat -tn | grep ':443'`
   must show your own public address as the remote end, not a `172.x` Docker address
   (the login lockout keys on it).
7. Every user changes their password; re-run the security checklist (spec 10 section 8).

An `up` without the public file puts Caddy back on `127.0.0.1` only (safe, but the public
address stops answering). To return to Tailscale: `up` without it and re-run
`tailscale serve --bg --https=443 http://127.0.0.1:8080`.

Everyday commands (from `/opt/fah`):

```bash
docker compose -f deploy/docker-compose.yml exec worker fah status   # collector health
docker compose -f deploy/docker-compose.yml logs -f --tail 50 worker # worker log
git pull && docker compose -f deploy/docker-compose.yml up -d --build # update (Tailscale mode)
git pull && docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.public.yml up -d --build # update (public domain: always both files)
docker compose -f deploy/docker-compose.yml exec worker fah diagnostics   # D1-D4, gate
docker compose -f deploy/docker-compose.yml exec worker fah replay --all  # after a PIPELINE_VERSION bump
bash deploy/publish-dev-data.sh                                         # dev dataset to branch dev-data
docker compose -f deploy/docker-compose.yml exec worker fah addon-check      # what the addon's records say about the game (P18)
docker compose -f deploy/docker-compose.yml exec worker fah users list       # accounts (P09B)
docker compose -f deploy/docker-compose.yml exec worker fah users add <name> # new account; asks the first password
docker compose -f deploy/docker-compose.yml exec worker fah users reset <name>   # new password, ends their sessions
docker compose -f deploy/docker-compose.yml exec worker fah users disable <name> # or enable
docker stats --no-stream                                                # memory per service
```

**Back to the code before P18.** Code from before an update does not work with a database
that the update has migrated: the pages open, but the `worker` restarts in a loop
(`database has migrations unknown to this code`) and no prices are collected. So a
migration has to be taken back too, for P18 the tables of the in-game addon. From
`/opt/fah`, with both compose files in the public mode and the first alone otherwise:

```bash
DC="docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.public.yml"
$DC exec worker fah backup    # as long as the new worker runs
git checkout COMMIT           # the last one without P18
$DC build && $DC stop worker api
$DC exec db psql -U fah -d fah -1 \
  -c "DROP TABLE addon_trade, addon_record, addon_character" \
  -c "DELETE FROM schema_migrations WHERE version = 23"
$DC up -d && $DC exec worker fah status
```

The trades that were booked from the addon's file stay; what it recorded and what you
answered goes. After the next update (`git checkout main` first) upload the file again: the
page then asks about these trades as if you had logged them by hand, and the answers it
offers leave the ledger as it is. What you had left out stands in the list again, with its
tick: leave it out again. Never delete the line in `schema_migrations` alone, or that update
stops at a table that is there already.
For an update with another migration: `git checkout COMMIT`, `$DC build`, then
`bash deploy/restore.sh live DUMP` with a backup from before the update. What was written
since then is lost.

Passwords (P09B): each user changes their own under Settings; the admin resets one on
the Users page or with `fah users reset <name>`. Either ends that user's sessions.
`APP_PASSWORD_HASH` no longer changes a password once the admin account has one. Each
new user also needs access to the app's Tailscale machine (share it with them in the
Tailscale admin console).

`publish-dev-data.sh` needs the deploy key `bootstrap.sh` creates
(`/root/.ssh/fah_dev_data`): add `/root/.ssh/fah_dev_data.pub` in the repository under
Settings > Deploy keys with write access. On a server installed before P04, create it
once with `ssh-keygen -t ed25519 -N "" -f /root/.ssh/fah_dev_data`. (A rerun of
`bootstrap.sh` makes the key too and is safe, but it is also an update: it pulls the
newest code and builds and starts the stack again, in the mode `deploy/.env` names.)

Data lives in the `pgdata` volume (database) and `/opt/fah/data` (raw archive, state).
