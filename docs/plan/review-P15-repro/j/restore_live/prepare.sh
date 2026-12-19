#!/usr/bin/env bash
# My own "live" database: a copy of the dev dataset with every time moved 3 days forward,
# so that its two days (2026-12-18, 2026-12-19) are among the last three, as on the VPS.
set -euo pipefail
P="psql -q -h 127.0.0.1 -p 54329 -U postgres -v ON_ERROR_STOP=1"
$P -d postgres -c "DROP DATABASE IF EXISTS fah_dev_j WITH (FORCE)" 2>/dev/null
createdb -h 127.0.0.1 -p 54329 -U postgres -T fah fah_dev_j
$P -d fah_dev_j -c "UPDATE snapshot SET ts = ts + interval '3 days', prev_ts = prev_ts + interval '3 days', fetched_at = fetched_at + interval '3 days', processed_at = processed_at + interval '3 days'; UPDATE sku_hour SET ts = ts + interval '3 days'; UPDATE sku_day SET day = day + 3;"
