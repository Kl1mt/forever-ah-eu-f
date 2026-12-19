#!/usr/bin/env bash
# Finding j-2: docs/operations.md section 6 (database password) with a password that is not plain
# letters and digits. Real `docker compose config` builds DATABASE_URL; libpq (psycopg) reads it.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; W="$(mktemp -d "$HERE/w.XXXXXX")"; mkdir -p "$W/deploy"
cp /home/user/forever-ah-eu-f/deploy/docker-compose.yml "$W/deploy/"
for pw in 'new one' 'p@ss:w/rd' 'pa$word' 'pa%41word'; do
  printf 'POSTGRES_PASSWORD=%s\n' "$pw" > "$W/deploy/.env"
  url=$(cd "$W" && docker compose -f deploy/docker-compose.yml config 2>/dev/null | grep -m1 'DATABASE_URL' | sed 's/^ *DATABASE_URL: //')
  echo "POSTGRES_PASSWORD=[$pw] -> DATABASE_URL [$url]"
  (cd /tmp/claude-0/s/086641157894/scratchpad/j/wt/backend && URL="$url" uv run -q python -c "
import os
from fah.config import database_url_problem
from psycopg import conninfo
u=os.environ['URL'].strip('\"')
p=database_url_problem(u)
if p: print('   worker and api refuse to start: DATABASE_URL cannot be parsed:', p)
else:
    d=conninfo.conninfo_to_dict(u); print('   libpq reads password=%r host=%r port=%r dbname=%r' % (d.get('password'),d.get('host'),d.get('port'),d.get('dbname')))
")
done
