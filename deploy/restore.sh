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
    # Whatever the restore does (a failed count check, an error, Ctrl-C), worker and api
    # are started again: `set -e` alone would leave them stopped.
    finish() {
      rc=$?
      trap - EXIT
      dc up -d || echo "could not start the services; run: docker compose ${files[*]} up -d" >&2
      if (( rc == 0 )); then
        echo "restored; check: docker compose -f deploy/docker-compose.yml exec worker fah status"
      else
        echo "restore FAILED (exit $rc); worker and api were started again." >&2
        echo "Read the lines above. A count MISMATCH: the database holds what the backup" >&2
        echo "could give. An error: run the restore again with a good dump." >&2
      fi
      exit "$rc"
    }
    trap finish EXIT
    dc run --rm --no-deps worker fah restore "$dump" --into fah --replace --migrate
    ;;
  *)
    sed -n '2,11p' "$0"
    exit 2
    ;;
esac
