#!/usr/bin/env bash
# Export the dev dataset on the VPS and publish it to the orphan branch `dev-data`
# (spec 10 section 6). Run as root from anywhere:  bash /opt/fah/deploy/publish-dev-data.sh
# Extra arguments go to `fah export-dev` (e.g. --days 30 --raw-days 14 --top 400).
# Needs the deploy key that bootstrap.sh creates, added with write access under the
# repository's Settings > Deploy keys. Each run replaces the branch with one fresh
# commit (force push), so the repository does not grow with every export.
# Market data only: the export holds no trades, settings or secrets.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/fah}"
KEY="${DEV_DATA_KEY:-/root/.ssh/fah_dev_data}"
REMOTE="${DEV_DATA_REMOTE:-git@github.com:Kl1mt/forever-ah-eu-f.git}"
LIMIT=$((250 * 1024 * 1024))  # as SIZE_LIMIT in backend/src/fah/devdata.py

[ -f "$KEY" ] || { echo "no deploy key at $KEY: run bootstrap.sh (or set DEV_DATA_KEY)" >&2; exit 1; }
cd "$APP_DIR"
docker compose -f deploy/docker-compose.yml exec -T worker fah export-dev "$@"

SRC="$APP_DIR/data/export/dev"
[ -f "$SRC/manifest.json" ] || { echo "export failed: no manifest in $SRC" >&2; exit 1; }
size=$(du -sb "$SRC" | cut -f1)
if [ "$size" -gt "$LIMIT" ]; then
    echo "export is $((size / 1048576)) MB, over $((LIMIT / 1048576)) MB; rerun with a smaller --raw-days, --top or --days" >&2
    exit 1
fi

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
git -C "$WORK" init -q -b dev-data
# -R, not -a: the export belongs to the fah user, and git (run as root) refuses a
# repository whose folder another user owns ("dubious ownership").
cp -R "$SRC"/. "$WORK"/
cat > "$WORK/README.md" <<'TXT'
# Dev dataset

Market data exported from the Forever AH Trader VPS by `deploy/publish-dev-data.sh`.
Load it in a session (from the repository root):

    git fetch origin dev-data
    mkdir -p data/export/dev && git archive FETCH_HEAD | tar -x -C data/export/dev
    cd backend && uv run fah import-dev --src ../data/export/dev

`manifest.json` says when it was made and what it holds.
TXT
git -C "$WORK" add -A
git -C "$WORK" -c user.name="fah VPS" -c user.email="fah@localhost" \
    commit -qm "dev data $(date -u +%Y-%m-%dT%H:%MZ)"
GIT_SSH_COMMAND="ssh -i $KEY -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new" \
    git -C "$WORK" push -f "$REMOTE" dev-data:dev-data
echo "published $((size / 1048576)) MB to the dev-data branch"
