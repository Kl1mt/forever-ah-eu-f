#!/usr/bin/env bash
# First install of Forever AH Trader on a fresh Debian 13 VPS (spec 10 section 2).
# Run as root:  bash bootstrap.sh
# Access is through Tailscale only: once you confirm that SSH over Tailscale works,
# the firewall admits nothing from the internet.
# Safe to run twice: every step checks before it acts, and an existing deploy/.env is
# never overwritten.
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/Kl1mt/forever-ah-eu-f.git}"
APP_DIR="${APP_DIR:-/opt/fah}"
APP_USER=fah
TS_HOSTNAME="${TS_HOSTNAME:-fah}"   # machine name in your tailnet
# Optional: TS_AUTHKEY=tskey-... joins the tailnet without the browser login.
# Optional: LOCKDOWN=yes closes public SSH without asking.

say() { printf '\n==> %s\n' "$*"; }

[ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }
. /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/etc/os-release
[ "${ID:-}" = debian ] || { echo "this script is for Debian (found ${ID:-unknown})" >&2; exit 1; }

say "Base packages"
export DEBIAN_FRONTEND=noninteractive
# Automatic updates can hold the dpkg lock on a fresh system; every apt-get waits for it
# (up to 15 minutes) instead of failing.
apt-get -o DPkg::Lock::Timeout=900 update -q
apt-get -o DPkg::Lock::Timeout=900 install -yq ca-certificates curl git gnupg openssh-client openssl ufw unattended-upgrades

say "Docker (from Docker's Debian repository)"
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
    install -m 0755 -d /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/debian/gpg -o /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/etc/apt/keyrings/docker.asc
    chmod a+r /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/etc/apt/keyrings/docker.asc
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/etc/apt/keyrings/docker.asc]" \
        "https://download.docker.com/linux/debian ${VERSION_CODENAME} stable" \
        > /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/etc/apt/sources.list.d/docker.list
    apt-get -o DPkg::Lock::Timeout=900 update -q
    apt-get -o DPkg::Lock::Timeout=900 install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin \
        docker-compose-plugin
fi
# Cap BuildKit's build cache (P13): every `up --build` adds to it; 7 GB was seen after
# P05. An existing daemon.json is left alone (add the "builder" block to it by hand).
if [[ ! -f /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/etc/docker/daemon.json ]]; then
    install -m 0755 -d /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/etc/docker
    echo '{"builder": {"gc": {"enabled": true, "defaultKeepStorage": "1GB"}}}' \
        > /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/etc/docker/daemon.json
    systemctl restart docker 2>/dev/null || true
elif ! grep -q '"builder"' /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/etc/docker/daemon.json; then
    echo "note: /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/etc/docker/daemon.json has no build-cache cap; see docs/operations.md"
fi
systemctl enable --now docker

say "Unattended security upgrades"
cat > /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF

say "Swap"
if [ -z "$(swapon --noheadings --show)" ]; then
    fallocate -l 2G /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/swapfile
    chmod 600 /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/swapfile
    mkswap /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/swapfile >/dev/null
    swapon /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/swapfile
    grep -q '^/tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/swapfile ' /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/etc/fstab || echo '/tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/swapfile none swap sw 0 0' >> /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/etc/fstab
    echo "added a 2 GB swap file"
else
    echo "swap already present"
fi

say "Tailscale (private access; nothing is opened to the internet)"
if ! command -v tailscale >/dev/null; then
    curl -fsSL "https://pkgs.tailscale.com/stable/debian/${VERSION_CODENAME}.noarmor.gpg" \
        -o /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/usr/share/keyrings/tailscale-archive-keyring.gpg
    curl -fsSL "https://pkgs.tailscale.com/stable/debian/${VERSION_CODENAME}.tailscale-keyring.list" \
        -o /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/etc/apt/sources.list.d/tailscale.list
    apt-get -o DPkg::Lock::Timeout=900 update -q
    apt-get -o DPkg::Lock::Timeout=900 install -yq tailscale
fi
systemctl enable --now tailscaled
if ! tailscale ip -4 >/dev/null 2>&1; then
    # Without TS_AUTHKEY this prints a login URL and waits until you open it.
    tailscale up --hostname="$TS_HOSTNAME" ${TS_AUTHKEY:+--auth-key="$TS_AUTHKEY"}
fi
TS_IP="$(tailscale ip -4 | head -n 1)"
[ -n "$TS_IP" ] || { echo "Tailscale is not connected; stopping before the firewall" >&2; exit 1; }
echo "Tailscale address: $TS_IP (name: $TS_HOSTNAME)"

say "Firewall: incoming traffic only through Tailscale"
ufw default deny incoming >/dev/null
ufw default allow outgoing >/dev/null
ufw allow in on tailscale0 >/dev/null
if ! ufw status | grep -q 'Status: active' || ufw status | grep -qE '^(22|80|443)/tcp +ALLOW'; then
    answer="${LOCKDOWN:-}"
    if [ -z "$answer" ]; then
        echo
        echo "Public SSH is about to be closed. Before you answer, open a SECOND terminal on a"
        echo "machine in your tailnet and check that this works:   ssh root@$TS_IP"
        echo "(This session stays open either way. If you lock yourself out, use your VPS"
        echo "provider's web console.)"
        read -rp "Type yes to close public SSH; anything else keeps port 22 open: " answer
    fi
    if [ "$answer" = yes ]; then
        for port in 22 80 443; do ufw delete allow "$port/tcp" >/dev/null 2>&1 || true; done
        echo "no port is open to the internet"
    else
        ufw allow 22/tcp >/dev/null
        echo "port 22 stays open to the internet; run again with LOCKDOWN=yes to close it"
    fi
fi
ufw --force enable >/dev/null
ufw status verbose | sed -n '1,12p'

say "User and code"
id "$APP_USER" >/dev/null 2>&1 || useradd --system --create-home --shell /usr/sbin/nologin "$APP_USER"
if [ ! -d "$APP_DIR/.git" ]; then
    git clone "$REPO_URL" "$APP_DIR"
else
    git -C "$APP_DIR" pull --ff-only
fi
# The code stays owned by root (updates run `git pull` as root); only data/ is the
# worker's, which runs as the fah user's uid (FAH_UID).
# data/icons before the first `up`: Caddy mounts it alone (P13), and Docker would create
# a missing one owned by root, where the worker could not write icons.
mkdir -p "$APP_DIR/data/icons"
chown -R "$APP_USER:$APP_USER" "$APP_DIR/data"

say "Configuration (deploy/.env)"
ENV_FILE="$APP_DIR/deploy/.env"
if [ ! -f "$ENV_FILE" ]; then
    read -rp "Blizzard client id: " client_id
    read -rsp "Blizzard client secret (hidden): " client_secret
    echo
    [ -n "$client_id" ] && [ -n "$client_secret" ] || { echo "both are required" >&2; exit 1; }
    umask 077
    # awk with ENVIRON copes with any character in the secret
    BZ_ID="$client_id" BZ_SECRET="$client_secret" \
    PG_PASS="$(openssl rand -hex 24)" SESS="$(openssl rand -hex 32)" \
    F_UID="$(id -u "$APP_USER")" F_GID="$(id -g "$APP_USER")" \
    awk '
        /^BLIZZARD_CLIENT_ID=/     { print "BLIZZARD_CLIENT_ID=" ENVIRON["BZ_ID"]; next }
        /^BLIZZARD_CLIENT_SECRET=/ { print "BLIZZARD_CLIENT_SECRET=" ENVIRON["BZ_SECRET"]; next }
        /^POSTGRES_PASSWORD=/      { print "POSTGRES_PASSWORD=" ENVIRON["PG_PASS"]; next }
        /^SESSION_SECRET=/         { print "SESSION_SECRET=" ENVIRON["SESS"]; next }
        /^FAH_UID=/                { print "FAH_UID=" ENVIRON["F_UID"]; next }
        /^FAH_GID=/                { print "FAH_GID=" ENVIRON["F_GID"]; next }
        { print }
    ' "$APP_DIR/deploy/env.example" > "$ENV_FILE"
    chown root:root "$ENV_FILE"
    chmod 600 "$ENV_FILE"
    echo "wrote $ENV_FILE"
else
    echo "$ENV_FILE exists, left unchanged"
fi

say "Deploy key for the dev dataset (deploy/publish-dev-data.sh)"
DEV_KEY=/tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/root/.ssh/fah_dev_data
if [ ! -f "$DEV_KEY" ]; then
    mkdir -p /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/root/.ssh && chmod 700 /tmp/claude-0/s/086641157894/scratchpad/j/repro/bootstrap_twice/fake.dC9r2p/root/.ssh
    ssh-keygen -q -t ed25519 -N "" -C "fah-dev-data@$TS_HOSTNAME" -f "$DEV_KEY"
    echo "created $DEV_KEY"
else
    echo "$DEV_KEY exists, left unchanged"
fi

say "HTTPS for the web app: tailscale serve -> Caddy on 127.0.0.1:${CADDY_PORT:-8080}"
# Needs MagicDNS and HTTPS certificates turned on in the Tailscale admin console (DNS page).
# The setting persists in tailscaled; running it again is harmless.
if ! tailscale serve --bg --https=443 "http://127.0.0.1:${CADDY_PORT:-8080}"; then
    echo "tailscale serve failed: enable HTTPS certificates in the Tailscale admin console"
    echo "(DNS page), then run: tailscale serve --bg --https=443 http://127.0.0.1:${CADDY_PORT:-8080}"
fi

say "Start the stack"
cd "$APP_DIR"
docker compose -f deploy/docker-compose.yml up -d --build
docker compose -f deploy/docker-compose.yml ps

cat <<EOF

Done. The worker polls every 3 minutes; the first snapshots appear within a few minutes.
Reach this server from your tailnet as $TS_HOSTNAME ($TS_IP): ssh root@$TS_HOSTNAME
In the Tailscale admin console, turn off key expiry for this machine, or it drops
out of the tailnet when its key expires (180 days by default).
Check it with:
  cd $APP_DIR && docker compose -f deploy/docker-compose.yml exec worker fah status
The web app's admin account needs a first password (the user name is ADMIN_USERNAME, default admin):
  cd $APP_DIR && docker compose -f deploy/docker-compose.yml run --rm --no-deps api fah set-password
  # paste the APP_PASSWORD_HASH line into $ENV_FILE, then:
  docker compose -f deploy/docker-compose.yml up -d api
Then open https://$TS_HOSTNAME.<your-tailnet>.ts.net (tailscale serve status shows the URL).
Add other users on the Users page or with: docker compose -f deploy/docker-compose.yml exec worker fah users add <name>
Update later with:
  cd $APP_DIR && git pull && docker compose -f deploy/docker-compose.yml up -d --build

Optional, to publish the dev dataset: add this public key in the repository under
Settings > Deploy keys, with "Allow write access" ticked:
  $(cat "$DEV_KEY.pub")
then run: bash $APP_DIR/deploy/publish-dev-data.sh
EOF
