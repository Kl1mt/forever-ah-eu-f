# Deploy

Target: Debian 13 VPS, 2 cores, 4 GB RAM (spec 10).

| File | Purpose |
|---|---|
| `bootstrap.sh` | First install, run once as root (safe to repeat): Docker, Tailscale, firewall (Tailscale only), swap, unattended upgrades, `fah` user, clone to `/opt/fah`, `deploy/.env`, start |
| `docker-compose.yml` | `db` (PostgreSQL 17), `worker`, `api` (FastAPI), `caddy` (frontend, `/api` proxy, `/icons`) |
| `Dockerfile.backend` | One image for the worker and the API |
| `Dockerfile.caddy` | Builds the frontend and Caddy with the login rate-limit module |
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
reboots (`tailscale serve status` shows it). No firewall port is opened. Set the login
password with `fah set-password` (see below); the `api` service restarts until
`APP_PASSWORD_HASH` is in `deploy/.env`.

Everyday commands (from `/opt/fah`):

```bash
docker compose -f deploy/docker-compose.yml exec worker fah status   # collector health
docker compose -f deploy/docker-compose.yml logs -f --tail 50 worker # worker log
git pull && docker compose -f deploy/docker-compose.yml up -d --build # update
docker compose -f deploy/docker-compose.yml exec worker fah diagnostics   # D1-D4, gate
docker compose -f deploy/docker-compose.yml exec worker fah replay --all  # after a PIPELINE_VERSION bump
bash deploy/publish-dev-data.sh                                         # dev dataset to branch dev-data
docker compose -f deploy/docker-compose.yml run --rm --no-deps api fah set-password  # new login password
docker stats --no-stream                                                # memory per service
```

A new password: run `fah set-password` as above, replace the `APP_PASSWORD_HASH=` line
in `deploy/.env` (keep the single quotes), then `docker compose -f
deploy/docker-compose.yml up -d api`. This also logs out every browser.

`publish-dev-data.sh` needs the deploy key `bootstrap.sh` creates
(`/root/.ssh/fah_dev_data`): add `/root/.ssh/fah_dev_data.pub` in the repository under
Settings > Deploy keys with write access. On a server installed before P04, create it
once with `ssh-keygen -t ed25519 -N "" -f /root/.ssh/fah_dev_data` (or rerun
`bootstrap.sh`, which is safe to run twice).

Data lives in the `pgdata` volume (database) and `/opt/fah/data` (raw archive, state).
