#!/usr/bin/env bash
# Start a throwaway local PostgreSQL for tests (spec 10 section 7).
#
#   scripts/dev-db.sh          start (creates the cluster on first run)
#   scripts/dev-db.sh stop     stop it
#   scripts/dev-db.sh reset    stop and delete it
#
# Uses the newest PostgreSQL under /usr/lib/postgresql (install with
# `apt-get install -y postgresql` if missing). Runs as the unprivileged `postgres`
# user when started as root. Listens on 127.0.0.1:${DEV_DB_PORT:-54329}, trust auth,
# databases `fah` and `fah_test`. Prints the DATABASE_URL to export.
set -euo pipefail

PORT="${DEV_DB_PORT:-54329}"
DIR="${DEV_DB_DIR:-/tmp/fah-dev-db}"
BIN="$(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | sort -V | tail -1 || true)"
if [[ -z "$BIN" ]]; then
  echo "No PostgreSQL found. Install it: apt-get install -y postgresql" >&2
  exit 1
fi

as_pg() {
  if [[ "$(id -u)" == "0" ]]; then
    runuser -u postgres -- "$@"
  else
    "$@"
  fi
}

case "${1:-start}" in
  start)
    if [[ ! -f "$DIR/PG_VERSION" ]]; then
      mkdir -p "$DIR"
      [[ "$(id -u)" == "0" ]] && chown postgres:postgres "$DIR"
      as_pg "$BIN/initdb" -D "$DIR" -U postgres -A trust -E UTF8 --locale=C.UTF-8 >/dev/null
    fi
    if ! as_pg "$BIN/pg_ctl" -D "$DIR" status >/dev/null 2>&1; then
      as_pg "$BIN/pg_ctl" -D "$DIR" -l "$DIR/server.log" -w \
        -o "-p $PORT -k /tmp -c listen_addresses=127.0.0.1 -c fsync=off -c timezone=Etc/UTC" start >/dev/null
    fi
    for db in fah fah_test; do
      if ! as_pg "$BIN/psql" -h 127.0.0.1 -p "$PORT" -U postgres -tAc \
          "SELECT 1 FROM pg_database WHERE datname='$db'" | grep -q 1; then
        as_pg "$BIN/createdb" -h 127.0.0.1 -p "$PORT" -U postgres "$db"
      fi
    done
    echo "PostgreSQL $("$BIN/postgres" --version | awk '{print $3}') running on port $PORT"
    echo "export DATABASE_URL=postgresql://postgres@127.0.0.1:$PORT/fah_test"
    ;;
  stop)
    as_pg "$BIN/pg_ctl" -D "$DIR" -m fast stop || true
    ;;
  reset)
    as_pg "$BIN/pg_ctl" -D "$DIR" -m fast stop 2>/dev/null || true
    rm -rf "$DIR"
    ;;
  *)
    echo "usage: $0 [start|stop|reset]" >&2
    exit 2
    ;;
esac
