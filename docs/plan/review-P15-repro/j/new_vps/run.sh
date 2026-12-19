#!/usr/bin/env bash
# Finding j-5: docs/operations.md "Disaster, new VPS" as written: bootstrap (starts the stack),
# copy the off-site backups in, "start", then restore.sh live. What the worker does to the
# copied backups between "start" and the restore. first_cycle.py: see ../restore_live.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; J="$(dirname "$(dirname "$HERE")")"; L="$J/repro/restore_live"
export WT="$J/wt"
APP="$(mktemp -d "$HERE/app.XXXXXX")"; mkdir -p "$APP/data"
P="psql -q -h 127.0.0.1 -p 54329 -U postgres -At"
echo "== the old VPS: this morning's backup, pulled to the user's computer"
bash "$L/prepare.sh"
(cd "$WT/backend" && DATA_DIR="$APP/offsite-src" DATABASE_URL="postgresql://postgres@127.0.0.1:54329/fah_dev_j" uv run -q fah backup >/dev/null 2>&1)
echo "== the new VPS: an empty database; the off-site copy is put into data/backups/"
$P -d postgres -c "DROP DATABASE IF EXISTS fah_rev_j_new WITH (FORCE)" 2>/dev/null; createdb -h 127.0.0.1 -p 54329 -U postgres fah_rev_j_new
cp -R "$APP/offsite-src/backups" "$APP/data/backups"
ls "$APP/data/backups/db" | sed 's/^/   before start: /'
echo "== 'start': the worker's first cycle on the new server, the same day"
(cd "$WT/backend" && DATA_DIR="$APP/data" DATABASE_URL="postgresql://postgres@127.0.0.1:54329/fah_rev_j_new" REPRO_HOURS_LATER=2 uv run -q python "$L/first_cycle.py" 2>/dev/null | cut -c1-260 | sed 's/^/   | /')
ls "$APP/data/backups/db" | sed 's/^/   after start:  /'
python3 -c "import json,glob; f=sorted(glob.glob('$APP/data/backups/db/*.json'))[-1]; c=json.load(open(f))['counts']; print('   newest side file', f.split('/')[-1], {k:c[k] for k in ('snapshot','sku_hour','sku_day','app_user','trade')})"
echo "== 'restore.sh live <newest dump>': the newest dump is now the one of the empty database"
(cd "$WT/backend" && DATA_DIR="$APP/data" DATABASE_URL="postgresql://postgres@127.0.0.1:54329/fah_rev_j_new" uv run -q fah restore latest --into fah_rev_j_new --replace --migrate 2>&1 | grep -E 'restoring|snapshot|sku_hour|hourly files|restore (OK|check)|failed' | cut -c1-200 | sed 's/^/   | /')
$P -d postgres -c "DROP DATABASE IF EXISTS fah_rev_j_new WITH (FORCE)"
