#!/usr/bin/env bash
# Reproduction for finding j-1: bootstrap.sh run a second time on a server in public-domain mode.
# The real deploy/bootstrap.sh is run with every system command replaced by a stub that
# records its arguments (bin/), in a fake root. Only absolute system paths are rewritten
# (/etc, /usr/share/keyrings, /swapfile, /root/.ssh -> $FAKE/...); the logic is untouched.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO=/home/user/forever-ah-eu-f
FAKE="$(mktemp -d "$HERE/fake.XXXXXX")"; mkdir -p "$FAKE/etc/apt/apt.conf.d" "$FAKE/etc/docker" "$FAKE/root/.ssh" "$FAKE/usr/share/keyrings" "$FAKE/opt"
printf 'ID=debian\nVERSION_CODENAME=trixie\n' > "$FAKE/etc/os-release"
: > "$FAKE/etc/fstab"
sed -e "s#/etc/#$FAKE/etc/#g" -e "s#/usr/share/keyrings#$FAKE/usr/share/keyrings#g" \
    -e "s#/swapfile#$FAKE/swapfile#g" -e "s#/root/.ssh#$FAKE/root/.ssh#g" \
    "$REPO/deploy/bootstrap.sh" > "$HERE/bootstrap.rewritten.sh"
export STUB_LOG="$HERE/calls.log" STUB_STATE="$FAKE/state" REPO
mkdir -p "$STUB_STATE"; : > "$STUB_LOG"
export PATH="$HERE/bin:$PATH" APP_DIR="$FAKE/opt/fah"

echo "########## first run (fresh server; answers: client id, secret, and 'yes' to close SSH)"
printf 'yes\nmy-client-id\nmy-client-secret\n' | bash "$HERE/bootstrap.rewritten.sh" > "$HERE/run1b.out" 2>&1
grep -n 'docker compose' "$STUB_LOG" | sed 's/^/   /'

echo "########## the user moves to the public domain as deploy/README.md says (steps 3 to 5)"
sed -i 's/^PUBLIC_DOMAIN=.*/PUBLIC_DOMAIN=fah.example.eu/' "$APP_DIR/deploy/.env"
tailscale serve --https=443 off
ufw allow 80/tcp; ufw allow 443/tcp
( cd "$APP_DIR" && docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.public.yml up -d --build )
cp "$APP_DIR/deploy/.env" "$HERE/env.before"
: > "$STUB_LOG"

echo "########## second run of bootstrap.sh (README: 'or rerun bootstrap.sh, which is safe to run twice')"
echo "" | bash "$HERE/bootstrap.rewritten.sh" > "$HERE/run2b.out" 2>&1 || echo "   second run exit code $?"
echo "--- commands the second run issued that change the running system:"
grep -nE '^(git|tailscale serve|tailscale up|ufw (allow|delete|default)|docker compose|systemctl restart)' "$STUB_LOG" | sed 's/^/   /'
echo "--- deploy/.env unchanged by the second run: $(cmp -s "$APP_DIR/deploy/.env" "$HERE/env.before" && echo yes || echo NO)"
echo "--- last 'docker compose ... up' of the second run:"
last="$(grep -E '^docker compose .* up ' "$STUB_LOG" | tail -1)"; echo "   $last"
echo "--- what that command makes of the caddy service (real 'docker compose config', same -f arguments, same .env):"
( cd "$APP_DIR" && /usr/bin/docker compose -f deploy/docker-compose.yml config 2>/dev/null \
  | awk '/^  caddy:/{c=1} c&&/^  [a-z]+:/&&!/caddy/{c=0} c' | grep -E 'SITE_ADDRESS|CLIENT_IP_MODE|host_ip|published|target' | sed 's/^/   /' )
echo "--- update command the second run prints for later:"
grep -A1 'Update later with' "$HERE/run2.out" | sed 's/^/   /'
