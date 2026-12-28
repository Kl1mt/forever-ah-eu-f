# Spec 10 — Deployment and operations

Target: the user's Debian 13 VPS, 2 cores, 4 GB RAM. Claude sessions cannot reach the
VPS. Every deploy is the user pasting a few commands the session gives them; each phase's
PR description ends with those commands.

## 1. Services (`deploy/docker-compose.yml`)

| Service | Image | Role | Memory limit |
|---|---|---|---|
| `db` | `postgres:17.12-trixie` (pinned in P13; `docs/operations.md` for upgrades) | database, volume `pgdata` | 1.5 GB |
| `worker` | backend image | poller, pipeline, hourly and daily jobs | 1.5 GB (1.2 GB until P13) |
| `api` | backend image | FastAPI on port 8000 (internal) | 400 MB |
| `caddy` | `caddy:2.11.9`, built with the rate-limit module `mholt/caddy-ratelimit` at `v0.1.0` and our own `deploy/caddy-limits` (section 8) (`Dockerfile.caddy`) | serves the built frontend and `/icons`, proxies `/api`; TLS by `tailscale serve`, or by Caddy itself in public mode (section 3) | 256 MB (100 MB until 2026-12-28) |

- One backend image (multi-stage Dockerfile, `python:3.13.18-slim-trixie`, `uv` 0.11.32, `uv sync --frozen`). The
  frontend is built in a Node stage and copied into the Caddy image. The backend image also holds the
  repository's `addon/` (`/app/addon`, named by `ADDON_DIR` in the image), which the API offers
  as a download (spec 12 section 11).
- All services `restart: unless-stopped`, with health checks, and log rotation
  (`max-size: 10m`, `max-file: 3`).
- Nothing is reachable from the internet: the VPS joins the user's Tailscale network and
  `ufw` admits incoming traffic only on `tailscale0` (decided 2026-12-15, see section 3).
  Docker-published ports bypass `ufw`, so any published port binds to `127.0.0.1` or the
  Tailscale address, never `0.0.0.0`. PostgreSQL is not published. The one exception is
  the public-domain mode (section 3): `docker-compose.public.yml` publishes Caddy's 80
  and 443 on all addresses, nothing else.
- Volumes: `pgdata`, and a bind mount `./data` for raw archive, state, icons, backups.
- Config through `deploy/.env` (from `env.example`): `BLIZZARD_CLIENT_ID`,
  `BLIZZARD_CLIENT_SECRET`, `POSTGRES_PASSWORD`, `APP_PASSWORD_HASH` (the admin's first
  password only, P09B), `ADMIN_USERNAME`, `SESSION_SECRET`,
  `SITE_ADDRESS`, `CADDY_PORT`, `PUBLIC_DOMAIN` (public mode only), `DISCORD_ADMIN_WEBHOOK_URL` and
  `DISCORD_USER_WEBHOOKS` (both optional, spec 09 section 4), retention values.
- The api reads the whole ledger of a user for each view of it, 70 MB for 100,000 trades.
  The Dashboard asks for four such views at once, Inventory for six; so only one ledger is
  in memory at a time (`one_at_a_time` in `fah.ledger.store`, P18). With 150,000 trades the
  api needs 221 MB for the Dashboard then, before 482, and as long as before.
- The worker is one process with one loop: poll every 3 minutes, and every 20 s
  around the expected hourly snapshot (spec 01 section 2); run the pipeline for
  each new snapshot one at a time; run hourly jobs after the pipeline; run daily jobs at
  05:00 realm time. No job overlaps another. Each run is logged to `job_run`. A step
  that fails is recorded there with its error and the cycle goes on with the next step
  (P15: also the rollup and the daily maintenance; a heartbeat file that cannot be
  written is logged and does not stop the loop). The daily maintenance is tried once
  per 05:00 slot by a running worker, also when it fails; a restarted worker tries a
  failed slot again.
- The worker's health check wants a heartbeat (`data/state/worker.heartbeat`) of the
  last 10 minutes. The worker writes it at the start and the end of every cycle and,
  since P15, before each chunk of 100 skus of the residual recompute (spec 06 section
  6): the Monday recompute alone took 12 minutes for the three houses with two days of
  history (measured 2026-12-16) and reads more rows with every day of history, so a
  wider window would be a guess. Docker only reports `unhealthy` (`docker compose
  ps`); nothing restarts the worker for it.
- Swap: the bootstrap script adds a 2 GB swap file if the VPS has none.

## 2. First install (`deploy/bootstrap.sh`, written in P02)

Run once as root on a fresh VPS: installs Docker from Docker's Debian repository, installs
Tailscale from its Debian repository and joins the tailnet as `fah` (browser login, or
`TS_AUTHKEY`), enables `ufw` admitting only `tailscale0` (public SSH is closed only after
the user confirms SSH over Tailscale works, or with `LOCKDOWN=yes`), enables unattended security upgrades, creates a `fah` user,
clones the repository to `/opt/fah`, creates `deploy/.env` by asking for the Blizzard
credentials (input hidden) and generating the other secrets, and starts the stack.
It must be safe to run twice. For a new server that gets a restore first (P15):
`ENV_FROM=FILE` takes a saved `deploy/.env` instead of asking (with this server's
`FAH_UID` and `FAH_GID`), and `START=no` starts nothing and prints the restore steps.

A later run pulls the newest code and starts the stack again in the mode `deploy/.env`
names (P15): with `PUBLIC_DOMAIN` set it uses both compose files and does not turn
`tailscale serve` on. It asks about public SSH only while the firewall is off or has a
rule for port 22, and never touches the rules for 80 and 443.

Updating later: `cd /opt/fah && git pull && docker compose -f deploy/docker-compose.yml
up -d --build` in Tailscale mode. In the public-domain mode (section 3, live since
2026-12-17) every command names both files, `-f deploy/docker-compose.yml -f
deploy/docker-compose.public.yml`: an `up` with the first alone takes ports 80 and 443
from Caddy and the public address stops answering. `docs/operations.md` section 2 has
the steps. Migrations run automatically when the worker starts (`fah migrate`), before
the poller. Older code refuses a database that newer code has migrated: the pages open,
but the worker restarts in a loop and collects nothing. The way back is in
`deploy/README.md` ("Back to the code before P18").

## 3. HTTPS and access

Decided 2026-12-15: **Tailscale only**. The user reaches the VPS and the app through
their tailnet; no port is open to the internet. **P05 chose `tailscale serve`:** it
terminates HTTPS for `https://fah.<tailnet>.ts.net` (certificate from Tailscale) and
forwards to Caddy, which listens on plain HTTP and is published only on
`127.0.0.1:${CADDY_PORT:-8080}`. `SITE_ADDRESS` stays `:80`. Prerequisites: MagicDNS and
HTTPS certificates on in the tailnet's admin console; `bootstrap.sh` runs
`tailscale serve --bg --https=443 http://127.0.0.1:8080` (persistent). Caddy trusts
`X-Forwarded-For` from private ranges only (tailscale serve reaches it through Docker's
port forward) and passes the client address to the API as `X-Real-IP`, which the login
lockout keys on. Caddy is built with `mholt/caddy-ratelimit` (10 login posts per minute
per address) because stock Caddy has no rate limiter.
The options below are kept for reference only.


- With a domain or subdomain pointing at the VPS: `SITE_ADDRESS=fah.example.com`, Caddy
  obtains the certificate by itself.
- Without one: the user gets a free hostname that points at the VPS (for example a
  DuckDNS name) and uses it as above. If the user prefers no public exposure at all,
  bind Caddy to localhost and reach it through an SSH tunnel or a private VPN; the app
  then runs over plain HTTP on the tunnel.

The app has its own login (spec 09). Caddy adds security headers and rate-limits `/api/login`.

**Several users (P09B).** The owner shares the app's Tailscale machine with each user
(Tailscale admin console, "Share"); accounts are created in the Users page or with
`fah users add <name>`. What the app already does for a later public address: session
cookies `Secure`, `HttpOnly`, `SameSite=Lax`; a CSRF check on every state-changing API
request (the `X-Requested-With: fah` header and an `Origin`/`Host` match, spec 09
section 1); rate limits per user (600 requests a minute, 60 of them writes) on top of
the login lockout per address and per username and Caddy's login limit; passwords of 12
characters or more; no sign-up.

**Moving to a public domain: plain DNS (decided 2026-12-17, live since 2026-12-17).**
The user chose a public name with an A record to the VPS and Caddy's own Let's Encrypt
certificate, over a Cloudflare Tunnel (no open ports, but Cloudflare sees the traffic).
The VPS's address being known is not the risk (the internet is scanned constantly and
certificates are logged publicly); what is reachable is Caddy and the app's login, while
SSH, the API, PostgreSQL and the worker stay unreachable from the internet.

How it is built:

- `deploy/docker-compose.public.yml`, used together with the main file, publishes Caddy
  on `80` and `443` (TCP) on all addresses and sets `SITE_ADDRESS` from
  `PUBLIC_DOMAIN`; compose refuses to start without it, so the app is never served over
  plain HTTP on the bare address. An `up` without the file leaves Caddy on `127.0.0.1`.
- The Caddyfile picks where the client address comes from by `CLIENT_IP_MODE`:
  `tailscale` (main file) trusts `X-Forwarded-For` from private ranges as above;
  `public` (public file) trusts no proxy, so the address is the connection's own and a
  forged `X-Forwarded-For` is ignored. Caddy passes `Host` unchanged (the CSRF origin
  check needs it) and the client address as `X-Real-IP` (the lockout keys on it).
- DNS gets an A record only, no AAAA: over IPv6 Docker's userland proxy would replace
  every client address with the bridge gateway's, so all IPv6 users would share one
  lockout key.
- Caddy's container health check uses a plain-HTTP site on `8081` (never published),
  because in public mode port 80 only redirects to HTTPS.

The move, in this order (commands in `deploy/README.md`):

1. Backups first (P13): a tested restore of the database and `.env` off the VPS.
2. DNS: the A record of the chosen name to the VPS's IPv4 address; low TTL.
3. `deploy/.env`: `PUBLIC_DOMAIN`, `APP_URL=https://<name>`, a new `SESSION_SECRET`
   (ends every session).
4. `tailscale serve --https=443 off`; `ufw allow 80,443/tcp`. SSH stays on Tailscale.
5. `up -d --build` with both compose files; check the certificate, the HTTP redirect,
   and that Caddy sees real client addresses.
6. Every user changes their password; reconsider two-factor login (decision 3 of P09B)
   and a stricter login limit; re-run the security checklist (section 8) against the
   public address.

## 4. Backups

Daily job: `pg_dump` in custom format of everything except the rows of `book_level`,
`sku_hour` and `sku_day`, to `data/backups/db/`, keep 7 daily and 4 weekly; `sku_hour`
and `sku_day` are written beside it as one file per day. User data (trades, settings,
watchlist, alerts) and metadata are always in the dump. A restore script and a tested
restore (into a scratch database) are part of P13.
Off-site copies are the user's choice; P13 documents `rclone` and `scp` variants.

As built in P13 (`fah.db.backup`; job `backup` in the worker right after the daily
maintenance; retried an hour after a failure, never every cycle):

- `data/backups/db/fah-<UTC stamp>.dump`: `pg_dump --format=custom --compress=zstd:3`
  of everything except the rows of `book_level`, `sku_hour` and `sku_day` (their
  definitions and every partition stay in). Kept: the 7 newest (one per UTC day), then the newest
  of each of the 4 ISO weeks before them. Count-based, so a pause in backups never
  deletes the old ones.
- `data/backups/db/fah-<UTC stamp>.json`: row counts of the key tables, taken in the
  same exported snapshot (`pg_export_snapshot`) as the dump and the day files. The dump
  is written as `.dump.tmp` and gets its name last, after the day files and this file
  (P15): a run that fails on the way removes both, so `latest` always has its counts.
  A run that was killed cannot do that: each run first removes the `.tmp` files older
  than a day from the three backup folders.
  The file also carries `born`, the time the database was set up (the oldest
  `schema_migrations.applied_at`; a restore keeps it). A backup refuses to run when the
  newest side file with a `born` names another one (P15 session 4: on a new server
  whose stack was started before the restore, the first backup of the new database
  rotated the copied dump of the same day away and became `latest`; restoring it gave
  an empty database and `restore OK`). Side files written before that carry no `born`
  and decide nothing.
- `data/backups/hourly/sku_hour-<UTC day>.csv.zst`: `sku_hour` per UTC day (CSV with a
  header, zstd 6), so an off-site pull copies about one new file a day. A finished day
  is written once, again while it is among the last 3 days, and again from the day
  before the oldest snapshot that was processed since the last successful backup
  started, less an hour (P15 session 4: the poller's recovery fills earlier days after
  an outage or a restore, three snapshots a stream and poll, so backups run while days
  still come back; a day older than 3 days kept the file written before). `fah backup
  --rewrite-from DAY` writes them again from a day on by hand; the current day is
  `<day>.part.csv.zst`, replaced each run. A file is deleted only when its day is older
  than `HOURLY_RETENTION_DAYS` plus 8 days (a week piece and a day) and older than the
  oldest `sku_hour` partition still in the database, never because the table is empty.
- `data/backups/daily/sku_day-<realm day>.csv.zst`: `sku_day` per realm day, written by
  the same rules, never deleted. Out of the dump because `sku_day` grows by about
  100,000 rows a day and is kept forever: in the dump each of the eleven copies would
  carry all of it; as day files each day is written once (P13 session 2).
- The book is not backed up (the next snapshot rebuilds it), nor `data/state` (lost
  state costs one transition its flows), `data/icons` and the residual cache (refetched
  and recomputed). The raw archive is optional off-site (about 70 MB a day).
- `fah restore DUMP|latest --into NAME [--replace] [--migrate] [--drop-after]` first
  reads the whole dump (`pg_restore --file=/dev/null`; P15: a dump that is missing or cut
  short is refused before `--replace` drops anything; `--list` would read only the table
  of contents), then creates
  the database, `pg_restore`s the dump, loads every daily file and the hourly files from
  the first day of the dump's oldest `sku_hour` partition on, and compares the counts
  with the side file (`restore OK` or `restore check FAILED`); `--migrate` then applies
  this code's pending migrations to the copy (the upgrade test). Older hourly files are
  skipped (P15): they outlive their partition by up to 8 days, and loading them would
  make the dropped partitions again and fail the count. Nothing after the dump's last
  snapshot (`max(snapshot.ts)`) is loaded either (P15): the day files are those of the
  newest backup, so for an older dump the files of later days are left out, `sku_hour`
  rows after that snapshot are deleted and, when anything was left out or deleted, the
  last two realm days of `sku_day` are rolled up again from the restored hours. For the
  newest dump nothing is left out and nothing is rolled up. The command prints a line
  for the skipped hourly files and one for what it left out and deleted after the dump
  (P15). After a restore into the configured database (a **live** restore) of a dump
  that is not the newest state, the files left out are of the state that was replaced:
  a later backup keeps the finished days it does not write again, so a later restore
  would load them and fail its count check (reproduced in P15 session 3). The restore
  moves them to `data/backups/replaced-<UTC stamp>/hourly` and `daily` (the user's
  answer to Q13, 2026-12-19: moved aside, never deleted). The files of the dump's last
  UTC day and last two realm days held later hours: they are copied there and written
  again from the restored database. The dumps made after the restored one go to its
  `db` folder with their side files: the rotation keeps one dump per UTC day, the
  newest, so the backup after a restore would remove a newer dump of the same day and
  with it the way back. A test restore moves nothing. To go back to a newer
  dump the files are copied back first
  (`docs/operations.md` section 4). A dump without snapshots
  gets no day file. A day file that cannot be read ends the restore with an error that
  names it (the database then holds the dump and the files loaded before it). So does
  a file that is cut short (P15 session 4): the zstd stream reader hands back what it
  could decode and then ends as at the end of a whole file, so such a file loaded with
  fewer rows and only the count check noticed; the loader now checks that the frame
  was read to its end.
  `deploy/restore.sh test` does that into `fah_restore` and drops it, also when the
  restore stopped on an error (P15 session 4: `--drop-after` drops a target the command
  made or was told to replace, whatever happens). The copy is built in the same
  PostgreSQL, on the disk the live database writes to, so a restore beside the live
  database is refused when it would not fit: with `need` = the size of the live
  database less the size of a target it replaces, it runs while `(used + need) / total`
  of the disk under `DATA_DIR` is 80% or less (the limit of the `disk` alert). On the
  62 GB disk with 41.6 GB used: a copy of 8 GB makes 49.6 GB, exactly 80%, and runs; a
  copy of 9 GB makes 50.6 GB, 81.6%, and is refused. `--no-disk-check` runs it anyway.
  `deploy/restore.sh live DUMP` stops `worker` and `api`, replaces `fah`, and starts them
  again whatever the result (P15); it exits non-zero and prints `restore FAILED` when
  the restore or its count check failed, or when a signal cut it off (the script does
  not read `$?` in its exit trap, which is 0 then).
  A restore into the configured database writes `data/backups/restore-unfinished.json`
  just before it drops that database and removes the file when it ended with `restore
  OK`. While the file is there `run_backup` writes and rotates nothing and fails with a
  text that says what to do (P15 session 4: the worker that `restore.sh` starts after a
  failed restore found a backup due, wrote one of the half-restored database over the
  day files of the last three days, and the rotation removed the dump of the same day,
  the one restored from). The job is retried hourly, so `job_failed` reports it after
  two tries. It ends with a good live restore, or when the user deletes the file (a
  count mismatch that the user accepts).
  After a live restore the worker processes the snapshots still in the raw archive.
- The backend image carries `postgresql-client-17` (Debian 13), the server's major.
- Off-site (the user's choice, 2026-12-17): the user's own computer pulls
  `data/backups/` over Tailscale; for the backups, nothing on the VPS holds credentials
  for another system (`docs/operations.md`). The VPS does hold one credential for
  another system: the deploy key of section 6, with write access to the repository.

## 5. Monitoring

- `GET /api/health` reports per stream the latest snapshot time, its age and its
  processing state (next expected time, rows, processed time, pipeline version, flows,
  snapshots in 24 hours); no error text, because the endpoint needs no login.
  `collector_stale` is true and `ok` false while any stream of a configured house is
  stale (spec 01 section 2, the rule of the built-in alert); `stale_streams` lists them
  as `house:kind`. The answer stays HTTP 200, so the container's health check, which
  reads only the status code, restarts nothing. `fah status` prints the same streams.
- Built-in alerts (spec 09): `collector_stale`, `disk`, `schema_drift`, plus `job_failed`
  when an hourly or daily job fails twice in a row, and `retention_refused` (P15) when
  the daily maintenance could not drop an hourly partition that is due. The `api`
  service evaluates them on a
  five-minute timer, independent of the worker, so a dead worker cannot silence them.
- `retention_refused` reads the newest diagnostic `hourly_retention` (next bullet). It
  holds while that diagnostic has `ok` false, with one subject per refused piece, so it
  fires once for a piece however many days the piece stays refused, and again for
  another piece. The text names the piece and the reason: the house-days without daily
  rows (at most ten), or the lock the drop did not get. A refused piece keeps every
  newer one too, so the hourly history grows until the cause is fixed
  (`fah rollup --from DAY --to DAY` for missing daily rows). Example: the diagnostic
  `{"refused": {"sku_hour_20261005": ["111/2026-10-05", "114/2026-10-06"]}}` gives the
  line "Retention refused: the daily maintenance did not drop sku_hour_20261005: no
  daily rows for house/day 111/2026-10-05, 114/2026-10-06. No newer piece is dropped
  before it". Test: `test_a_refused_hourly_retention_alerts_the_admins`.
- The daily maintenance job creates the `sku_hour` partitions (week pieces) of the coming
  eight days, applies retention (spec 02 section 7; first it rolls up a house-day that
  lacks its daily rows, and it stores the result as the diagnostic `hourly_retention`,
  spec 03 section 6), prunes the raw archive (by date; a file not processed yet waits up
  to 14 days, spec 01 section 3), deletes the
  rows of `job_run`, `diagnostic` and `alert_event` older than 90 days (P15; spec 02
  section 7 lists the rows it keeps; the counts are in the job's detail as
  `logs_pruned`) and what the in-game addon recorded in sessions that began more than 90
  days ago (P18, spec 13 section 9; `addon_records_pruned`), vacuums, records table sizes
  and disk use in `diagnostic`.
- What the in-game addon costs on the disk (P18; from 76 evenings on PostgreSQL 17): a
  user who records 5,000 things every evening has 130 MB of records after 90 days, and no
  more after that; the trades made of them and their links are 0.6 MB an evening and stay
  for good. A dump grows by about 4 MB. Each evening writes 6 MB of WAL, which stays
  within `max_wal_size` (1 GB) as before.
- Built-in alerts go to the admins' Discord channel (`DISCORD_ADMIN_WEBHOOK_URL`) and
  to no user's channel. Without it they appear only in the app, for admins; the System
  page shows a banner for any active built-in alert. `fah discord-test` (in the `api` or
  `worker` container) sends a test message to that channel, `--user NAME` to a user's
  channel. `DISCORD_WEBHOOK_URL`, the one shared channel until P15, is no longer used:
  the worker and the api log a warning at start while it is the only Discord variable
  set.
- As built (P11): `fah.alerts.timer` runs as an asyncio task started by the api's
  lifespan (`ALERT_TIMER`, default on), first 30 s after start, then every 300 s; each
  run evaluates the built-in rules, sends due briefings and delivers waiting events.
  `collector_stale` is per stream (`house:kind`) on the newest processed snapshot, so a
  stopped worker fires within five minutes of the 100-minute mark (also during the
  weekly maintenance gap, which is longer than 100 minutes). `job_failed`: the last two
  finished runs of a job failed. `disk`: over 80% of the data volume (the api mounts
  `data/` read-only). `schema_drift`: a `schema_drift` diagnostic newer than the stream's
  newest processed snapshot. Tests: `test_stale_alert_from_the_api_timer_without_a_worker`,
  `test_the_api_starts_its_own_alert_timer`.
- Every webhook URL (the admins' and each user's) is a `Secret` (masked in `repr`) and
  lives in `.env` only; `fah.alerts.channels` installs a log filter that redacts webhook
  paths in httpx's request log lines.

## 6. Development data

Later phases need real history to develop against. Two mechanisms:

1. **Fixtures in the repository**: small recorded API samples and synthetic series for
   unit tests (always available, tiny).
2. **Dev dataset from the VPS**: `fah export-dev --days 21 --top 400` writes Parquet files
   (items, skus, `sku_hour` and `sku_day` for the 400 most traded skus per house, the
   bonus suffixes without Wowhead's tooltip text, the vendor list, the snapshot rows, and
   48 hours of normalized snapshots cut to those skus) into `data/export/dev/`, under
   250 MB, with a `manifest.json`. "Most traded" is the estimated gold sold in the window
   (then listed quantity). Where those skus lack an item that the page checks need, the
   export adds the most traded one, with its rows in every file for its house (nothing is
   added otherwise): two variants of one gear item, both on the market of one house if there
   are such, else at least one of them; and a sku on the market with under 48 covered hours,
   so without a sales rate (spec 04). "On the market" means the newest snapshot. The manifest
   and the command's output name what was added (`added`) and what no sku could serve
   (`lacking`). No watchlist, no statistics, no account data: a watchlist is
   a user's data, and the branch is public. `deploy/publish-dev-data.sh`
   commits that folder as a single fresh commit to the orphan branch `dev-data` and
   force-pushes it (the branch never accumulates history). A session loads it with
   `git fetch origin dev-data`, `git archive FETCH_HEAD | tar -x -C data/export/dev` and
   `fah import-dev --src ../data/export/dev` (into an empty database; `--force` replaces
   the market tables). The data is market data only; trades and settings are never
   exported.
   The export runs beside the worker, in its container, so it reads the tables in parts of
   20,000 rows (`PART_ROWS`): 30 days (822,000 hourly rows) then take about 370 MB of memory,
   and 2.2 GB when all rows are Python values at once.
   The backtest needs more order books than 48 hours: `--raw-days 14` sets the days of
   normalized snapshots, and the size limit went from 50 to 200 MB for that export (P16,
   2026-12-23) and to 250 MB for one with `--raw-days 22` (2026-12-27; `SIZE_LIMIT` in
   `fah.devdata` and `LIMIT` in the publish script).

   Pushing from the VPS needs a deploy key with write access; `bootstrap.sh` creates the
   key (`/root/.ssh/fah_dev_data`) and prints the public half for the user to add in the
   repository settings (Deploy keys, write access). If the
   user would rather not, they can upload the export file to the session by hand.

## 7. Session environment

P01 makes the test suite runnable in a Claude cloud session and records the commands in
STATUS.md "How to run": installing `uv`, a local PostgreSQL for database tests (Debian
package, started as an unprivileged cluster by `scripts/dev-db.sh`), Node for the
frontend. Tests that need a database are marked `db` and skipped with a clear message
when none is running; a phase's acceptance criteria say when they must run.

Live Blizzard calls from a session use credentials the user enters in the secure
credential form for host `oauth.battle.net` (basic auth); the code then needs only dummy
values in its environment. Never ask the user to paste a secret into the chat.

## 8. Security checklist (verified in P13)

- No secret in the repository, the images or the logs. `.env` is mode 600.
- Session cookie flags as in spec 09; login rate limit; argon2 hash; CSRF header and
  origin check on writes; rate limits per user (P09B).
- The size of a request's body is limited by Caddy and again by the api, which reads a
  body whole (P13): 256 KB, and more on three paths only. The saved file of the in-game
  addon (`POST /api/addon/upload`, P18) may have 8 MB, the trades CSV
  (`POST /api/trades/import`) 6 MB, of which the import accepts 5, and the answers to the
  list of the addon's records (`POST /api/addon/book`) 5 MB: 60,000 entries, the most that
  a list can have, are 3.7 MB in the load tests, and would be 4.9 if house and item were
  asked for each. Caddy lets 16 KB through for a login.
- The import of that file needs much of the api's 400 MB, so upload, inbox, booking,
  undo, the switch of a character and the deletion work on one request at a time over all
  users, in the order in which they come (P18, spec 13 section 1, "Memory"); whoever has
  waited 25 seconds gets a 503. An upload over a slow line holds one of the two places for
  files in memory as long as it takes: 8 MB at 100 kB a second came through in 78 seconds.
  A user has one of them at most, so one guest cannot keep the others out. Caddy ends an
  upload of which nothing has come for 60 seconds (measured with 2.11.9),
  so a browser that sleeps keeps nobody waiting for longer, and any upload after 5 minutes.
- A body is in memory from its first byte until its request ends, also when the rest never
  comes. So each of the three paths takes one body of a user at a time (`fah.api.places`):
  the next one waits outside, where nobody reads it, and gets a 503 after 25 seconds.
  Before, with 6 MB for every path, a user who was logged in and left 58 requests of 5.9 MB
  each unfinished (60 writes a minute are allowed) brought the api over its 400 MB in 3
  seconds. Now the same takes 24 MB at most, and 58 bodies as large as each path allows
  take 38 (measured 2026-12-27).
- A whole body may take 5 minutes, on every path (`read_body` in the Caddyfile). One user can
  then have 360 unfinished at most: writes are counted by the minute, and 5 minutes touch six
  of those. With that many, renewed again and again, the api has 230 MB at most (measured
  2026-12-27). The 60 seconds without data count as before.
- The 5 minutes are a compromise, because they count for the upload too: 8 MB need a line
  of 27 kB a second, and the 5 MB that the addon writes at most (spec 12) one of 17. A
  slower upload is ended, and the page says that the file could not be sent.
- An answer must be sent 7 minutes after its request began (`write`). That is longer than the
  5 minutes, so that the slowest upload, its wait of 25 seconds included, still gets an answer.
- Caddy limits what it serves at once, with and without a login (`deploy/caddy-limits`, a
  small module of our own, because Caddy has no such setting). An address is an IPv4 address
  or the /64 of an IPv6 one. The container itself (health check) is not counted.

  | | per address | in all | above it |
  |---|---|---|---|
  | open connections (`conn_limit`) | 64, in public mode only | 400 | closed at once |
  | running requests (`active_limit`) | 100 | 250 | 429 |

  A request counts until its answer is sent. Behind Tailscale all connections have the same
  address, so only their sum is limited there. Ten signed-in people behind one address who
  open the same page at the same moment stay below the limits (measured 2026-12-28 with the
  Dashboard, Market, Crafting, Inventory and Flips). Many addresses together can still use up
  the sums; others are then refused until places are free, but Caddy keeps running.
- No HTTP/3 (`protocols h1 h2`; `443/udp` is not published): `conn_limit` counts TCP only.
- The frontend's files are compressed with brotli and gzip when the image is built
  (`deploy/precompress.mjs`), and Caddy sends those. It compresses only the api's answers
  itself, with gzip.
- The login lock (spec 09 section 1) is kept in the api's memory: five wrong passwords
  in 15 minutes, or twenty in a day, per username and per address. A locked user is let
  in again with `fah users unlock <name>` (no restart, P15); a restart of the api
  clears every lock.
- No port open to the internet (`ufw status`: only `tailscale0` allowed); no Docker port
  published on `0.0.0.0`. In public mode (section 3): only `80/tcp` and `443/tcp`
  are open, both Caddy's, and `ss -tlnp` shows nothing else listening on a public
  address; SSH by key only (the user confirms); Tailscale key expiry is
  off for the server.
- Dependencies pinned by lock files; `uv` and `npm` audits clean or explained.
- Outbound requests go only to Tailscale's coordination and relay servers, `oauth.battle.net`, `eu.api.blizzard.com`,
  `render.worldofwarcraft.com`, `nether.wowhead.com`, `wow.zamimg.com`, the Discord
  webhook host and, for the dev dataset, GitHub.
