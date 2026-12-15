# Deploy

Target: Debian 13 VPS, 2 cores, 4 GB RAM (spec 10).

| File | Purpose |
|---|---|
| `bootstrap.sh` | First install, run once as root (safe to repeat): Docker, Tailscale, firewall (Tailscale only), swap, unattended upgrades, `fah` user, clone to `/opt/fah`, `deploy/.env`, start |
| `docker-compose.yml` | `db` (PostgreSQL 17) and `worker`; P05 adds `api` and `caddy` |
| `Dockerfile.backend` | One image for the worker (and the API from P05) |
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

Everyday commands (from `/opt/fah`):

```bash
docker compose -f deploy/docker-compose.yml exec worker fah status   # collector health
docker compose -f deploy/docker-compose.yml logs -f --tail 50 worker # worker log
git pull && docker compose -f deploy/docker-compose.yml up -d --build # update
docker compose -f deploy/docker-compose.yml exec worker fah diagnostics   # D1-D4, gate
docker compose -f deploy/docker-compose.yml exec worker fah replay --all  # after a PIPELINE_VERSION bump
bash deploy/publish-dev-data.sh                                         # dev dataset to branch dev-data
```

`publish-dev-data.sh` needs the deploy key `bootstrap.sh` creates
(`/root/.ssh/fah_dev_data`): add `/root/.ssh/fah_dev_data.pub` in the repository under
Settings > Deploy keys with write access. On a server installed before P04, create it
once with `ssh-keygen -t ed25519 -N "" -f /root/.ssh/fah_dev_data` (or rerun
`bootstrap.sh`, which is safe to run twice).

Data lives in the `pgdata` volume (database) and `/opt/fah/data` (raw archive, state).
