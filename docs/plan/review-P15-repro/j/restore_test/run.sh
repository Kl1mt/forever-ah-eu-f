#!/usr/bin/env bash
# Finding j-4: what `deploy/restore.sh test` needs and leaves. Real restore.sh, real `fah`;
# docker is ../restore_live/bin/docker; the live database is my copy fah_dev_j.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; J="$(dirname "$(dirname "$HERE")")"; L="$J/repro/restore_live"
export WT="$J/wt"
APP="$(mktemp -d "$HERE/app.XXXXXX")"; mkdir -p "$APP/deploy" "$APP/data"
cp /home/user/forever-ah-eu-f/deploy/restore.sh "$APP/deploy/"; : > "$APP/deploy/.env"
export DATA_DIR="$APP/data" LIVE_DB=fah_dev_j SCRATCH_DB=fah_restore_j STUB_LOG="$APP/docker-calls.log" FIRST_CYCLE="$L/first_cycle.py"
export DATABASE_URL="postgresql://postgres@127.0.0.1:54329/$LIVE_DB"
P="psql -h 127.0.0.1 -p 54329 -U postgres -At"
size() { $P -d postgres -c "SELECT coalesce((SELECT pg_size_pretty(pg_database_size(datname)) FROM pg_database WHERE datname='$1'), 'does not exist')"; }
bash "$L/prepare.sh"
(cd "$WT/backend" && uv run -q fah maintenance >/dev/null 2>&1 && uv run -q fah backup >/dev/null 2>&1)
echo "live database: $(size fah_dev_j) (sku_hour $($P -d fah_dev_j -c "SELECT pg_size_pretty(sum(pg_total_relation_size(inhrelid))) FROM pg_inherits WHERE inhparent='sku_hour'::regclass"), book_level $($P -d fah_dev_j -c "SELECT pg_size_pretty(pg_total_relation_size('book_level'))"))"
echo "== a) what the test restore builds beside it (same command as restore.sh test, without --drop-after, to measure)"
(cd "$WT/backend" && uv run -q fah restore latest --into fah_restore_j --replace --migrate | tail -1)
echo "scratch database fah_restore_j, in the same PostgreSQL: $(size fah_restore_j)"
echo "== b) bash deploy/restore.sh test, when the load fails on the way (one day file cut to half)"
f="$DATA_DIR/backups/hourly/sku_hour-2026-12-18.csv.zst"; head -c $(( $(stat -c %s "$f") / 2 )) "$f" > "$f.cut"; mv "$f.cut" "$f"
set +e; PATH="$L/bin:$PATH" bash "$APP/deploy/restore.sh" test 2>&1 | cut -c1-150 | sed 's/^/   | /'; echo "   exit code ${PIPESTATUS[0]}"; set -e
echo "scratch database after the failed test: $(size fah_restore_j)   <- not dropped, nothing says so"
$P -d postgres -c "DROP DATABASE IF EXISTS fah_restore_j WITH (FORCE)" >/dev/null
