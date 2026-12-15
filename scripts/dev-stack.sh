#!/usr/bin/env bash
# Run the API and the built frontend locally against the seeded database (P05 page
# checks). Plain HTTP, so the session cookie is sent without Secure (COOKIE_SECURE=false).
#
#   scripts/seed-dev.sh && scripts/dev-stack.sh      # then open http://127.0.0.1:4173
#
# The login password is DEV_PASSWORD (default `dev-password-123`). Stop with Ctrl-C.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export DATABASE_URL="${SEED_DATABASE_URL:-postgresql://postgres@127.0.0.1:${DEV_DB_PORT:-54329}/fah}"
export DATA_DIR="${DATA_DIR:-$ROOT/data}"
export COOKIE_SECURE=false SERVE_ICONS=true
export SESSION_SECRET="${SESSION_SECRET:-dev-only-session-secret-0123456789abcdef}"
cd "$ROOT/backend"
APP_PASSWORD_HASH="$(printf '%s\n' "${DEV_PASSWORD:-dev-password-123}" | uv run -q fah set-password --stdin | sed -n "s/^APP_PASSWORD_HASH='\(.*\)'$/\1/p")"
export APP_PASSWORD_HASH
uv run -q fah api --port 8000 &
API_PID=$!
trap 'kill $API_PID 2>/dev/null' EXIT
cd "$ROOT/frontend"
[[ -d node_modules ]] || npm ci
[[ -d dist ]] || npm run build
npx vite preview --host 127.0.0.1 --port 4173 --strictPort
