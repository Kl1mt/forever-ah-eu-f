#!/usr/bin/env bash
# Seed a local database with the published dev dataset (branch `dev-data`) for page
# checks and Playwright (P05). Uses the dev PostgreSQL from scripts/dev-db.sh, database
# `fah` (the tests use `fah_test`), and data/ for the normalized snapshots.
#
#   scripts/seed-dev.sh            fetch dev-data, migrate, import (replaces market data)
#
# Then runs the daily job so the System page has diagnostics and job runs. Prints the
# DATABASE_URL to export. Start the API and frontend with scripts/dev-stack.sh.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

scripts/dev-db.sh >/dev/null
export DATABASE_URL="${SEED_DATABASE_URL:-postgresql://postgres@127.0.0.1:${DEV_DB_PORT:-54329}/fah}"
export DATA_DIR="${DATA_DIR:-$ROOT/data}"

git fetch -q origin dev-data
rm -rf data/export/dev && mkdir -p data/export/dev
git archive FETCH_HEAD | tar -x -C data/export/dev

cd backend
uv run -q fah migrate
uv run -q fah import-dev --src ../data/export/dev --force
# The daily job records diagnostics (D1 to D4, lifecycle, sizes) and a job_run row;
# a rollup adds another, so the System page shows real rows.
uv run -q fah maintenance >/dev/null
uv run -q fah rollup --from 2026-12-15 >/dev/null
uv run -q python -m tests.seed_onboarded >/dev/null  # page checks skip the setup wizard
echo "seeded; export DATABASE_URL=$DATABASE_URL DATA_DIR=$DATA_DIR"
