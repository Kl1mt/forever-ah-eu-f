#!/usr/bin/env bash
# First install of Forever AH Trader on a fresh Debian 13 VPS (spec 10 section 2).
# Run as root:  bash bootstrap.sh
# Safe to run twice: every step checks before it acts, and an existing deploy/.env is
# never overwritten.
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/Kl1mt/forever-ah-eu-f.git}"
APP_DIR="${APP_DIR:-/opt/fah}"
APP_USER=fah

say() { printf '\n==> %s\n' "$*"; }

[ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }
. /etc/os-release
[ "${ID:-}" = debian ] || { echo "this script is for Debian (found ${ID:-unknown})" >&2; exit 1; }

say "Base packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -yq ca-certificates curl git gnupg openssl ufw unattended-upgrades

say "Docker (from Docker's Debian repository)"
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc]" \
        "https://download.docker.com/linux/debian ${VERSION_CODENAME} stable" \
        > /etc/apt/sources.list.d/docker.list
    apt-get update -q
    apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin \
        docker-compose-plugin
fi
systemctl enable --now docker

say "Firewall (22, 80, 443)"
ufw allow 22/tcp >/dev/null
ufw allow 80/tcp >/dev/null
ufw allow 443/tcp >/dev/null
ufw --force enable >/dev/null
ufw status | head -n 1

say "Unattended security upgrades"
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF

say "Swap"
if [ -z "$(swapon --noheadings --show)" ]; then
    fallocate -l 2G /swapfile
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
    swapon /swapfile
    grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
    echo "added a 2 GB swap file"
else
    echo "swap already present"
fi

say "User and code"
id "$APP_USER" >/dev/null 2>&1 || useradd --system --create-home --shell /usr/sbin/nologin "$APP_USER"
if [ ! -d "$APP_DIR/.git" ]; then
    git clone "$REPO_URL" "$APP_DIR"
else
    git -C "$APP_DIR" pull --ff-only
fi
# The code stays owned by root (updates run `git pull` as root); only data/ is the
# worker's, which runs as the fah user's uid (FAH_UID).
mkdir -p "$APP_DIR/data"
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

say "Start the stack"
cd "$APP_DIR"
docker compose -f deploy/docker-compose.yml up -d --build
docker compose -f deploy/docker-compose.yml ps

cat <<EOF

Done. The worker polls every 3 minutes; the first snapshots appear within a few minutes.
Check it with:
  cd $APP_DIR && docker compose -f deploy/docker-compose.yml exec worker fah status
Update later with:
  cd $APP_DIR && git pull && docker compose -f deploy/docker-compose.yml up -d --build
EOF
