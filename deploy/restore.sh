#!/usr/bin/env bash
# Restore a backup (spec 10 section 4, docs/operations.md). Run from /opt/fah.
#
#   bash deploy/restore.sh test [DUMP]   # into a scratch database `fah_restore`: prints
#                                        # the row counts against the backup, applies
#                                        # pending migrations to the copy, drops it again
#   bash deploy/restore.sh live DUMP     # replaces the live database `fah` (asks first)
#
# DUMP is a file name in data/backups/db/ (fah-YYYYMMDDTHHMMSSZ.dump) or `latest`
# (default for `test`). The day files in data/backups/hourly/ and daily/ are loaded too.
# Nothing is copied off the VPS or deleted except the database being replaced.
set -euo pipefail

cd "$(dirname "$0")/.."
mode="${1:-}"
dump="${2:-latest}"

files=(-f deploy/docker-compose.yml)
if grep -qE '^PUBLIC_DOMAIN=.+' deploy/.env 2>/dev/null; then
  files+=(-f deploy/docker-compose.public.yml)
fi
dc() { docker compose "${files[@]}" "$@"; }

if [[ "$dump" != latest ]]; then
  name="$(basename "$dump")"
  if [[ ! -f "data/backups/db/$name" ]]; then
    echo "no such dump: data/backups/db/$name" >&2
    ls -1 data/backups/db/*.dump 2>/dev/null | tail -n 12 >&2 || true
    exit 1
  fi
  dump="/data/backups/db/$name"
fi

case "$mode" in
  test)
    # The worker image has pg_restore; --no-deps leaves the running services alone.
    dc run --rm --no-deps worker fah restore "$dump" --into fah_restore --replace \
      --migrate --drop-after
    ;;
  live)
    if [[ "$dump" == latest ]]; then
      echo "name the dump for a live restore (ls data/backups/db/)" >&2
      exit 1
    fi
    echo "This REPLACES the live database 'fah' with $dump."
    echo "Data newer than the backup is lost, except snapshots still in the raw archive,"
    echo "which the worker processes again on its first poll."
    read -r -p "Type 'restore' to go on: " answer
    [[ "$answer" == restore ]] || { echo "stopped, nothing changed"; exit 1; }
    dc stop worker api
    dc run --rm --no-deps worker fah restore "$dump" --into fah --replace --migrate
    dc up -d
    echo "restored; check: docker compose -f deploy/docker-compose.yml exec worker fah status"
    ;;
  *)
    sed -n '2,11p' "$0"
    exit 2
    ;;
esac
