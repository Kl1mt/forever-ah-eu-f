# Operations

How to run Forever AH Trader on the VPS: install, update, back up, restore, fix common
failures, rotate secrets, upgrade. The design is in `docs/spec/10-ops.md`; first install
and the public-domain switch are in `deploy/README.md`.

Every command runs as root from `/opt/fah`. The site runs in public-domain mode, so
every `docker compose` call names both files. Set this once per shell:

```bash
cd /opt/fah && DC="docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.public.yml"
```

(In Tailscale-only mode, leave out the second `-f`.)

## 1. What runs where

| Piece | Where | Backed up |
|---|---|---|
| `db` PostgreSQL 17 | volume `pgdata` | daily dump and day files (section 3) |
| `worker` (poller, pipeline, hourly and daily jobs) | `data/raw`, `data/state` | no: raw is re-fetchable for 3 days, state costs one transition its flows |
| `api` (FastAPI, alert timer) | none of its own | |
| `caddy` (web app, TLS in public mode, `/icons`) | `data/icons` (read-only) | no: refetched |
| configuration and secrets | `deploy/.env` (mode 600) | **by hand**, kept apart from the backups (section 3) |
| backups | `data/backups/` | pulled off the VPS by your computer (section 3) |

**Discord channels.** There is no shared channel. Make one private Discord channel for
the admins and one for each user who wants Discord messages (in Discord: create the
channel, let only that person and the admins see it, then channel settings,
Integrations, Webhooks, New Webhook, Copy Webhook URL). In `deploy/.env`:

```
DISCORD_ADMIN_WEBHOOK_URL=https://discord.com/api/webhooks/ID/TOKEN
DISCORD_USER_WEBHOOKS=login1=https://discord.com/api/webhooks/ID/TOKEN,login2=https://discord.com/api/webhooks/ID/TOKEN
```

The names before `=` are the login names of the app, in any case; the pairs stand on one
line, separated by commas, without spaces or quotes. System alerts (a stale collector, a
failed job, a login lockout, a problem report) go to the admins' channel only; a user's
alerts, daily plan and digest go to that user's channel only. A user without a pair gets
them in the app only, and the Alerts page says "No Discord channel is set up for your
account. Ask the admin." To add or change a channel, edit the line and run
`$DC up -d api worker`; test with `$DC exec api fah discord-test` (the admins' channel)
and `$DC exec api fah discord-test --user NAME`. A wrong line stops the worker and the
api at start with a message that names the variable and the login, never the webhook.
The old `DISCORD_WEBHOOK_URL` is no longer read; while it is the only Discord variable
the worker and the api say so once in their log at each start. The webhook URLs are
secrets: they live in `deploy/.env` only.

Daily jobs run at 05:00 Paris time: maintenance (partitions, retention, archive pruning,
vacuum, sizes), then the backup. Retention (`deploy/.env`): `HOURLY_RETENTION_DAYS=70`
(chosen 2026-12-17) and `RAW_RETENTION_DAYS=30` (2026-12-18; 14 before). The projection
is in `docs/plan/STATUS.md` ("Data collection").

- Hourly history: the 70 days are counted back from the newest processed snapshot, not
  from the clock, so nothing is dropped while nothing is collected. A piece goes only
  when every day in it has its daily rows; the maintenance first fills a day that lacks
  them. If a piece is still refused, the System page shows the diagnostic
  `hourly_retention` as "check" and the admins get the alert "Retention refused", once
  per piece (in the app and in the admins' Discord channel): the result names the piece
  and the house and day, and `fah rollup --from DAY --to DAY` is the fix. The first drop is the
  December 2026 partition on 2027-03-12.
- Raw archive: raw bodies are kept 3 days, normalized files `RAW_RETENTION_DAYS`. A
  file the worker has not processed yet (it is behind, or a stream fails) is kept until
  it is, at most 14 days. The maintenance job's detail shows the count under
  `prune_waiting` (System page, Jobs); 0 is the normal value.
- The job list, the diagnostics and the alert history are kept 90 days (the last two
  runs of each job, the newest diagnostic of each kind and each rule's last event stay
  longer). The first rows go on 2027-03-15.

## 2. Update

```bash
git pull
$DC build
bash deploy/restore.sh test      # the new code's migrations on a copy of today's backup
$DC up -d
$DC exec worker fah status
```

`restore.sh test` restores the latest backup into a scratch database `fah_restore`,
checks every row count against the backup, applies the new code's pending migrations to
the copy, prints them, and drops the copy. Run it before `up` when an update brings a
migration (`backend/src/fah/db/migrations/`); `restore OK` and no error from the
migrations means the live database will take them.

Migrations run by themselves when the `worker` starts, before it polls. The `api` does
not run them and does not wait for them: for a moment it answers on the old tables.
When a migration adds something the new api reads (0019 of P15: two columns of the user
table, read at every request; 0023 of P18: the tables of the in-game addon, read by the
Dashboard, the Inventory and the Import page), the new api cannot answer until the worker
has applied it: the pages show an error for the few seconds that takes. If
a migration fails, the worker restarts in a loop and the api keeps running on the old
tables, so always end an update with the last line above. It fails on a worker that is
not running; then:

```bash
$DC ps                           # worker "restarting" instead of "running"
$DC logs --tail 50 worker        # the migration and its error
```

The PR of each phase lists its own deploy commands; they take precedence.

To go back to older code after an update with a migration, follow `deploy/README.md`,
"Back to the code before P18". A `git checkout` alone leaves the worker in a loop of
restarts, and no prices are collected.

## 3. Backups

The worker writes one backup a day after the maintenance job (`job_run` job `backup`,
retried an hour after a failure; two failures in a row raise the `job_failed` alert):

- `data/backups/db/fah-<UTC time>.dump`: everything except the rows of `book_level`,
  `sku_hour` and `sku_day`. Kept: the 7 newest days, then one for each of 4 weeks.
- `data/backups/db/fah-<UTC time>.json`: row counts for the restore check.
- `data/backups/hourly/sku_hour-<UTC day>.csv.zst`: one file per day (about 43 MB),
  kept for the retention plus 8 days.
- `data/backups/daily/sku_day-<realm day>.csv.zst`: one file per day, kept forever.

A finished day's file is written once, and again while the day is among the last three
or when one of its snapshots was processed since the last backup (the worker catching up
from the archive after an outage or a restore). A backup by hand, or one that writes the
day files again from a day on:

```bash
$DC exec worker fah backup
$DC exec worker fah backup --rewrite-from 2026-12-16
ls -lh data/backups/db | tail
```

### Off-site copy (your computer pulls)

For the backups, nothing on the VPS holds credentials for another system: your own
computer, on your Tailscale network, copies `data/backups/` over SSH. Changed or new files only; a day file
is written once, so a daily pull moves about 50 MB plus one dump.

Once, on the VPS: a pull-only account that can read the backups and nothing else.
`rrsync` comes with Debian's `rsync` package.

```bash
apt-get install -y rsync
useradd --create-home --shell /bin/sh fahpull
install -d -m 700 -o fahpull -g fahpull /home/fahpull/.ssh
echo 'command="/usr/bin/rrsync -ro /opt/fah/data/backups/",restrict ssh-ed25519 AAAA...your key... you@pc' \
  > /home/fahpull/.ssh/authorized_keys
chown fahpull:fahpull /home/fahpull/.ssh/authorized_keys && chmod 600 /home/fahpull/.ssh/authorized_keys
```

Use a new key made for this on your computer (`ssh-keygen -t ed25519 -f ~/.ssh/fah_pull`).
`fah` below is the VPS's Tailscale name.

**Linux or macOS**, daily with cron (`crontab -e`), at a time your computer is on:

```bash
30 12 * * * rsync -a -e "ssh -i ~/.ssh/fah_pull" fahpull@fah:/ ~/fah-backups/ >> ~/fah-backups.log 2>&1
```

**Windows**: install WSL (`wsl --install`, Debian), then in Debian `sudo apt install
rsync openssh-client`, put the key in `~/.ssh/`, and run the same `rsync` line from Task
Scheduler: action `wsl.exe`, arguments `-d Debian -- rsync -a -e "ssh -i
/home/<you>/.ssh/fah_pull" fahpull@fah:/ /mnt/c/fah-backups/`.

No `--delete`: a wiped or damaged VPS cannot empty your copy. Old dumps pile up locally;
delete them by hand now and then, but keep every `hourly/` and `daily/` file.

**`deploy/.env`**: copy it once, and again after every change, to somewhere apart from
the backups (a password manager is ideal). It holds the Blizzard secret, the database
password and the session secret; without it a restore needs new ones.

```bash
cat deploy/.env      # copy the text into your password manager
```

## 4. Restore

**Test (monthly, and after any change to backups):**

```bash
bash deploy/restore.sh test                  # latest dump; or name one from data/backups/db/
```

It prints each table's count in the backup and in the copy, `restore OK` when all
match, the migrations it applied, and drops the copy (also when it stops on an error).

The copy is built inside the same PostgreSQL, so the test needs about as much free disk
as the database is large. It refuses to start when the copy would take the disk past
80% ("not enough free disk for a copy of the database") and changes nothing then. By
the projection in `docs/plan/STATUS.md` ("Data collection") that happens from about
February 2027; how the test is done from then on is still to decide.

**Disaster, same VPS** (database lost or corrupt):

```bash
ls data/backups/db/*.dump | tail -3
bash deploy/restore.sh live fah-20261218T040012Z.dump   # asks first; stops worker and api
$DC exec worker fah status
```

Run it inside `tmux` (`apt-get install -y tmux`, then `tmux`): a restore takes minutes,
and a lost SSH session would cut it off in the middle. If the session was lost anyway:

```bash
docker ps --no-trunc | grep 'fah restore'      # a line: the restore still runs, wait
ls data/backups/restore-unfinished.json        # the file is there: it did not end well
```

While that file is there, run the same `restore.sh live` again (inside `tmux`). No
backup is written in the meantime, as described below.

The script starts worker and api again whatever happens. When the restore or its count
check fails it prints `restore FAILED` and exits non-zero: read the lines above it. A
dump that is missing or cut short is refused before the old database is touched.

**After `restore FAILED` no backup is written** until a live restore ends with `restore
OK`. The database may be incomplete then, and a backup of it would replace the day files
of the last three days and the dump of the same day. The worker runs and collects, the
`backup` job fails every hour with a text that says this (System page, Jobs), and the
`job_failed` alert comes after two tries. Nothing in `data/backups/` changes meanwhile.
What to do:

- An error (`restore failed: ...`): fix what the line names (a damaged day file: take a
  good copy from your off-site backup) and run the same `restore.sh live` again.
- A count `MISMATCH` that you accept (the database holds what the backup could give):
  `rm data/backups/restore-unfinished.json`, and the next backup is written within an
  hour.

Restoring a dump that is not the newest gives the database as it was at that dump's
last snapshot: day files of later days are left out, later hours are deleted and the
daily rows of the last two days are computed again from the restored hours. Hourly
files of days that retention had already dropped are skipped. `fah restore` prints a
line for each of the two when it happened ("... were not loaded"); for the newest dump
before the first retention drop it prints neither.

**After a live restore of a dump that is not the newest**, the day files of the days
after that dump belong to the state the restore replaced. The restore moves them by
itself into `data/backups/replaced-<UTC time of the restore>/` and prints the folder's
name; it deletes nothing. The files of the dump's own last days (one hourly file, two
daily files) are copied there too and written again from the restored database, because
they held later hours. The dumps made after the one you restored go to its `db/` folder,
each with its `.json` file: the next backup keeps one dump per day, the newest, and would
otherwise remove a dump of the same day. The next backups write the days that come back
from the archive.

`replaced-<time>/` is then the only copy on the server of the newer dumps you did not
restore and of their days (your off-site copy has them too, until its next sync). It
takes as much disk as those dumps and files did, and nothing removes it. Keep it until
you are sure you will not go back to one of them, then delete it:

```bash
ls data/backups/replaced-*/db data/backups/replaced-*/hourly | head -20
rm -r data/backups/replaced-20261219T101500Z          # when you no longer need it
```

Your off-site copy is pulled without deleting, so the files moved aside here stay in
`hourly/` and `daily/` on your computer. The worker writes most of those days again as
it recovers them, and the next pull replaces the files. A day that did not come back
keeps its old file on your computer, and a restore from that copy would end with a count
`MISMATCH`. Two days after the restore, list those files on the VPS and delete the same
names on your computer:

```bash
cd /opt/fah/data/backups
ls replaced-*/hourly/* replaced-*/daily/* 2>/dev/null | while read -r f; do
  [ -e "${f#*/}" ] || echo "${f#*/}"; done; cd /opt/fah
```

To go back to a newer dump after all, copy the files back first, then restore it:

```bash
cp -a data/backups/replaced-20261219T101500Z/. data/backups/
bash deploy/restore.sh live fah-20261218T040012Z.dump
```

The worker then processes the snapshots still in the archive since the dump (up to
3 days of raw JSON; normalized files for `RAW_RETENTION_DAYS`, 30 on the VPS since
2026-12-18). Hours between the dump and the last archived snapshot come back; earlier
gaps do not.

**Disaster, new VPS.** Restore first, start afterwards. `START=no` makes the install
script start nothing, and `ENV_FROM` puts your saved `deploy/.env` in place (the script
sets the ids of the new server's `fah` user in it). `NEW` is the new server's address.

```bash
# on your computer
scp fah.env root@NEW:/root/fah.env                     # your saved deploy/.env
# on the new server
curl -fsSLO https://raw.githubusercontent.com/Kl1mt/forever-ah-eu-f/main/deploy/bootstrap.sh
ENV_FROM=/root/fah.env START=no bash bootstrap.sh
# on your computer
rsync -a ~/fah-backups/ root@NEW:/opt/fah/data/backups/
# on the new server
cd /opt/fah && chown -R fah:fah data && rm /root/fah.env
docker compose -f deploy/docker-compose.yml build
docker compose -f deploy/docker-compose.yml up -d db
ls data/backups/db/*.dump | tail -3
bash deploy/restore.sh live fah-20261218T040012Z.dump  # by name; starts everything when done
```

Then, for the public domain: point the DNS A record at the new address and follow steps
4 to 6 of "Public domain" in `deploy/README.md`.

If the stack was started before the restore (the script run without `START=no`), no
harm is done to the backups: the worker of a new database writes no backup into a
folder that holds the backups of another one (the `backup` job fails with "holds the
backups of another database"). Run `restore.sh live` as above and backups go on.

## 5. Common failures

| Symptom | Check | Fix |
|---|---|---|
| `collector_stale` alert (a stream has no processed snapshot newer than 100 minutes) | `$DC ps` first (the worker "running", "restarting" or "unhealthy"); `$DC logs --tail 100 worker`; `$DC exec worker fah status` (works only while the worker runs; it names the stale streams, as does `/api/health` in `stale_streams`) | Blizzard's weekly maintenance (Wednesday about 01:00 to 04:00 UTC) skips snapshots: wait. Worker exited: `$DC up -d worker`. Worker "unhealthy" (it hangs; Docker does not restart it for that, and `up -d` does nothing to a running container): `$DC restart worker`. Worker "restarting": the log names the cause (a failed migration: section 2). Blizzard 401: section 6. |
| `disk` alert (over 80%) | System page, Storage; `df -h /`; `docker system df` | `docker builder prune -f` (build cache); `docker image prune -f`; `du -sh data/backups/replaced-*` (folders a live restore left, section 4: delete them when you no longer need them); see STATUS "Data collection" for the retention and the `sku_day` decision. |
| `retention_refused` alert (the daily clean-up kept a piece of old hourly history) | System page, Diagnostics, `hourly_retention`: the piece, the house and the day | `$DC exec worker fah rollup --from DAY --to DAY`. For "no lock": a session holds `sku_hour` (a dump, a transaction left open); the next daily run tries again. |
| `job_failed` (a job failed twice in a row) | System page, Jobs, its error; `$DC logs worker` | Fix the cause; the job reruns on its own schedule. |
| `schema_drift` (Blizzard changed a field) | System page, Diagnostics; the raw body stays in `data/raw/json` | Collection of that stream stops until the format returns or the code is changed. Open a session with the diagnostic. |
| Worker restarts repeatedly | `$DC ps`; `docker inspect --format '{{.State.OOMKilled}}' $( $DC ps -q worker )` | Out of memory: `mem_limit` is in `docker-compose.yml`. `memory.peak` alone says little, because it counts file cache too and stops at the limit. Note in a session what went to swap (`$DC exec worker cat /sys/fs/cgroup/memory.swap.peak`), the kills (`$DC exec worker cat /sys/fs/cgroup/memory.events`) and the output of "The worker's memory by day" below the table. |
| Worker restarts repeatedly, and its log says `database has migrations unknown to this code` | `$DC logs --tail 50 worker` | Older code runs on a database that a newer version has migrated: `deploy/README.md`, "Back to the code before P18". Or go forward again: `git checkout main && git pull`, then the update as always. |
| Database will not start | `$DC logs --tail 100 db` | Disk full: free space first. Corruption: section 4. |
| One user is locked out of login (429 "too many failed logins") | the alert "Login lockout" in the app names the account | `$DC exec worker fah users unlock <name>`. The lock on the name, and on the addresses the wrong passwords came from, is lifted at that user's next login; nothing restarts. Five wrong passwords in 15 minutes lock a name (15 minutes, then 1 hour, 6 hours, a day); twenty in a day lock it for a day. |
| Everyone is locked out of login (429) | the api log: `$DC logs api \| grep -i lock` | Lockouts are in memory: `$DC restart api` clears them all. |
| Forgot the admin password | | `$DC exec worker fah users reset <admin name>` |
| After an upload of the addon's file the page says that a character "belongs to another user of this tool" (P18) | whose it is: `$DC exec db psql -U fah -d fah -c "SELECT username, name FROM addon_character JOIN app_user USING (user_id)"` | A character belongs to the account that uploaded it first. In that account: Inventory, "Import", "Characters", "Delete the addon's data" (its trades stay), then upload the file again in the right one. Without that account: `$DC exec db psql -U fah -d fah -c "DELETE FROM addon_character WHERE name = '<name>'"`. |
| Certificate error in public mode | `$DC logs caddy \| grep -i acme` | DNS A record still points at the VPS; ports 80 and 443 open (`ufw status`). |
| A page is slow | System page, Performance (slowest routes since the api started, job durations) | Report it with the route and its p95. |

**The worker's memory by day.** `worker_peak_mb` is the most that the worker's process has held
since it started, so a low value after a high one is a restart. It cannot show more than the
container's limit: a value that stays just above 1,500 means that the rest went to swap.
Since the statistics work in parts (2026-12-28) about 910 is the most to expect, at the daily run
after 05:00 Paris.
`million_rows` is the largest residual cache of the day, `longest_stats_s` its longest
statistics run.

```bash
$DC exec db psql -U fah -d fah -P pager=off -c "SELECT started_at::date AS day, round(max((detail->>'peak_rss_mb')::numeric)) AS worker_peak_mb, round(max((detail->>'cache_rows')::numeric) / 1e6, 1) AS million_rows, round(max((detail->'seconds'->>'total')::numeric)) AS longest_stats_s, count(*) FILTER (WHERE status = 'failed') AS failed FROM job_run WHERE job IN ('pipeline', 'stats') GROUP BY 1 ORDER BY 1"
```

## 6. Rotating secrets

All in `deploy/.env`, then restart the services that read them. Save the new file
apart (section 3).

- **Blizzard client secret** (at develop.battle.net, your client, "Generate new
  secret"): set `BLIZZARD_CLIENT_SECRET`, then `$DC up -d worker`. Check
  `$DC exec worker fah status` after the next poll (3 minutes).
- **Session secret** (logs everyone out): `SESSION_SECRET=$(openssl rand -hex 32)` in
  `.env`, then `$DC up -d api`.
- **Database password**: letters and digits only. The password becomes part of an
  address (`DATABASE_URL`), where a space, `@`, `:`, `/`, `%` or `$` changes its
  meaning: worker and api would not start, with the old password already gone. Make
  one as `bootstrap.sh` does, then set it in the database and in `.env`:

  ```bash
  NEW=$(openssl rand -hex 24)
  $DC exec db psql -U fah -d fah -c "ALTER USER fah PASSWORD '$NEW'"
  sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$NEW/" deploy/.env
  $DC up -d worker api && $DC exec worker fah status
  ```

  (The `db` service reads `POSTGRES_PASSWORD` only when it creates an empty volume.)
- **Discord webhooks**: delete the webhook in Discord (channel settings, Integrations,
  Webhooks) and create a new one. Put it in `deploy/.env`: the admins' channel in
  `DISCORD_ADMIN_WEBHOOK_URL`, a user's channel in that user's pair of
  `DISCORD_USER_WEBHOOKS`. `$DC up -d api worker`, then `$DC exec api fah discord-test`
  (the admins' channel) or `$DC exec api fah discord-test --user NAME`; the user can also
  press "Send test message" on the Alerts page. Section 1 says how the channels are set
  up.
- **App passwords**: each user under Settings; an admin on the Users page or
  `$DC exec worker fah users reset <name>` (ends that user's sessions). A reset account
  must choose a new password at its next login.
- **Log a user out everywhere** without changing the password:
  `$DC exec worker fah users disable <name>`, then `$DC exec worker fah users enable
  <name>`. A logout in the app does the same for the user who logs out.

## 7. Upgrades

Image versions are pinned (`deploy/docker-compose.yml`, `deploy/Dockerfile.*`):
PostgreSQL `17.12-trixie`, Python `3.13.18-slim-trixie`, `uv` 0.11.32, Node `22.22`,
Caddy `2.11.9`. Python and JavaScript packages are pinned by `backend/uv.lock` and
`frontend/package-lock.json`. Debian security updates on the host install themselves
(unattended upgrades).

**A minor PostgreSQL release** (17.12 to 17.13): no dump needed. Keep the `-trixie`
suffix: another Debian has another glibc, whose different text sort order would
corrupt the text indexes.

```bash
sed -i 's/postgres:17.12-trixie/postgres:17.13-trixie/' deploy/docker-compose.yml
$DC pull db && $DC up -d db && $DC exec db psql -U fah -d fah -c 'SELECT version()'
```

(That edit belongs in the repository too, so make it in a session and `git pull`.)

**A major PostgreSQL release** (17 to 18), in a session: the data directory format
changes, so the database moves by dump and restore. The backend image's
`postgresql-client-17` (`Dockerfile.backend`) must move to the new major with the server
(a client older than the server cannot dump it). Steps: a fresh backup, `$DC stop worker
api`, a new volume for the new image, start `db`, `bash deploy/restore.sh live <that
dump>` with the new client, check counts, `$DC up -d`. Keep the old volume until the
new one has run for a week.

**Python, Node, Caddy, `uv` or package updates**: in a session, change the pin, run the
tests and the page checks, deploy as in section 2.

## 8. Docker build cache

Every `build` adds to BuildKit's cache. `deploy/bootstrap.sh` caps it at 1 GB on a new
server. On a server installed before P13, `/etc/docker/daemon.json` exists without the
cap; add it by hand (merge the `"builder"` key into the file's JSON if it already holds
other settings):

```bash
cat /etc/docker/daemon.json 2>/dev/null
echo '{"builder": {"gc": {"enabled": true, "defaultKeepStorage": "1GB"}}}' > /etc/docker/daemon.json
systemctl restart docker && docker builder prune -f && docker system df
```

Restarting Docker restarts every service; the worker catches up by itself.

## 9. Security checks

The checklist is spec 10 section 8; P13 ticked it with evidence in STATUS.md. To repeat
it after a change to the server:

```bash
ufw status verbose
ss -tlnp | grep -v '127.0.0.1\|::1'
stat -c '%a %U' deploy/.env                     # 600 root
grep -E '^(PasswordAuthentication|PermitRootLogin|KbdInteractiveAuthentication)' /etc/ssh/sshd_config /etc/ssh/sshd_config.d/*.conf
$DC logs --since 24h 2>&1 | grep -iE 'secret|password|webhook|authorization' | head
docker history --no-trunc fah-backend | grep -iE 'secret|password' ; docker history --no-trunc fah-caddy | grep -iE 'secret|password'
```

SSH must accept keys only (`PasswordAuthentication no`, `PermitRootLogin
prohibit-password`). To switch it, first check from your computer that a key logs in
without a password (`ssh -o PasswordAuthentication=no -o KbdInteractiveAuthentication=no
root@fah true`), then, keeping that session open:

```bash
sed -i 's/^PasswordAuthentication yes/PasswordAuthentication no/; s/^PermitRootLogin yes/PermitRootLogin prohibit-password/' /etc/ssh/sshd_config && sshd -t && systemctl reload ssh
```

and test a key login from a second terminal before closing the first. The VPS
provider's web console is the way back in if it fails.
