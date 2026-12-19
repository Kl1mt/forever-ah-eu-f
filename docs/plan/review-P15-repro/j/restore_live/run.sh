#!/usr/bin/env bash
# Finding j-3: a live restore that fails after the old database is dropped, then the worker
# that restore.sh starts again. The real deploy/restore.sh and the real `fah` commands run;
# `docker` is bin/docker (see its header), the "live" database is my copy fah_dev_j of the dev
# dataset with every time moved 3 days forward (prepared beforehand), so that its days are recent.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; J="$(dirname "$(dirname "$HERE")")"
export WT="$J/wt"
APP="$(mktemp -d "$HERE/app.XXXXXX")"; mkdir -p "$APP/deploy" "$APP/data"
cp /home/user/forever-ah-eu-f/deploy/restore.sh "$APP/deploy/"
printf 'PUBLIC_DOMAIN=fah.example.eu\n' > "$APP/deploy/.env"
export DATA_DIR="$APP/data" LIVE_DB=fah_dev_j SCRATCH_DB=fah_restore_j STUB_LOG="$APP/docker-calls.log" FIRST_CYCLE="$HERE/first_cycle.py"
export DATABASE_URL="postgresql://postgres@127.0.0.1:54329/$LIVE_DB"
REALPATH="$PATH"; export PATH="$HERE/bin:$PATH"
B="$DATA_DIR/backups"
rows() { "$WT/backend/.venv/bin/python" "$HERE/rows.py" "$B"/hourly/* "$B"/daily/*; }
counts() { python3 -c "import json,sys; c=json.load(open(sys.argv[1]))['counts']; print('   side file', sys.argv[1].split('/')[-1], {k:c[k] for k in ('snapshot','sku_hour','sku_day')})" "$1"; }

bash "$HERE/prepare.sh"
echo "== 1. the daily jobs: maintenance, then the backup (documented commands)"
(cd "$WT/backend" && uv run -q fah maintenance >/dev/null 2>&1 && uv run -q fah backup >/dev/null 2>&1)
ls "$B/db" | sed 's/^/   /'; rows
A="$(ls "$B"/db/*.dump | tail -1)"; counts "${A%.dump}.json"

echo "== 2. one day file cannot be read (cut to half its size)"
f="$B/hourly/sku_hour-2026-12-18.csv.zst"; head -c $(( $(stat -c %s "$f") / 2 )) "$f" > "$f.cut"; mv "$f.cut" "$f"

echo "== 3. two hours later: bash deploy/restore.sh live $(basename "$A")"
export REPRO_HOURS_LATER=2
set +e; echo restore | bash "$APP/deploy/restore.sh" live "$(basename "$A")" 2>&1 | sed 's/^/   | /'; rc=${PIPESTATUS[1]}; set -e
echo "   exit code of restore.sh: $rc"
echo "   docker calls: $(tr '\n' ';' < "$STUB_LOG" | cut -c1-400)"

echo "== 4. the backup folder afterwards"
ls "$B/db" | sed 's/^/   /'; rows
NEW="$(ls "$B"/db/*.dump | tail -1)"; counts "${NEW%.dump}.json"
[ -f "$A" ] && echo "   the dump that was restored from is still there" || echo "   the dump that was restored from ($(basename "$A")) is GONE"

echo "== 5. bash deploy/restore.sh test (latest)"
set +e; bash "$APP/deploy/restore.sh" test 2>&1 | grep -E 'restoring|snapshot|sku_hour|sku_day|restore (OK|check)|FAILED' | sed 's/^/   | /'; set -e
