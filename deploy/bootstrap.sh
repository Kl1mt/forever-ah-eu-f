#!/usr/bin/env bash
# First install of Forever AH Trader on a fresh Debian 13 VPS (spec 10 section 2).
# Run as root:  bash bootstrap.sh
# Access is through Tailscale only: once you confirm that SSH over Tailscale works,
# the firewall admits nothing from the internet.
# Safe to run twice: every step checks before it acts, and an existing deploy/.env is
# never overwritten. A later run also pulls the newest code and starts the stack again,
# in the mode deploy/.env names (with PUBLIC_DOMAIN set: both compose files, and
# `tailscale serve` is left off).
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/Kl1mt/forever-ah-eu-f.git}"
APP_DIR="${APP_DIR:-/opt/fah}"
APP_USER=fah
TS_HOSTNAME="${TS_HOSTNAME:-fah}"   # machine name in your tailnet
# Optional: TS_AUTHKEY=tskey-... joins the tailnet without the browser login.
# Optional: LOCKDOWN=yes closes public SSH without asking.
# Optional, for a new server that gets a restore first (docs/operations.md section 4):
#   ENV_FROM=/root/fah.env   use this saved deploy/.env instead of asking
#   START=no                 install everything, start nothing

say() { printf '\n==> %s\n' "$*"; }

[ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }
. /etc/os-release
[ "${ID:-}" = debian ] || { echo "this script is for Debian (found ${ID:-unknown})" >&2; exit 1; }

say "Base packages"
export DEBIAN_FRONTEND=noninteractive
# Automatic updates can hold the dpkg lock on a fresh system; every apt-get waits for it
# (up to 15 minutes) instead of failing.
apt-get -o DPkg::Lock::Timeout=900 update -q
apt-get -o DPkg::Lock::Timeout=900 install -yq ca-certificates curl git gnupg openssh-client openssl ufw unattended-upgrades

say "Docker (from Docker's Debian repository)"
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc]" \
        "https://download.docker.com/linux/debian ${VERSION_CODENAME} stable" \
        > /etc/apt/sources.list.d/docker.list
    apt-get -o DPkg::Lock::Timeout=900 update -q
    apt-get -o DPkg::Lock::Timeout=900 install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin \
        docker-compose-plugin
fi
# Cap BuildKit's build cache (P13): every `up --build` adds to it; 7 GB was seen after
# P05. An existing daemon.json is left alone (add the "builder" block to it by hand).
if [[ ! -f /etc/docker/daemon.json ]]; then
    install -m 0755 -d /etc/docker
    echo '{"builder": {"gc": {"enabled": true, "defaultKeepStorage": "1GB"}}}' \
        > /etc/docker/daemon.json
    systemctl restart docker 2>/dev/null || true
elif ! grep -q '"builder"' /etc/docker/daemon.json; then
    echo "note: /etc/docker/daemon.json has no build-cache cap; see docs/operations.md"
fi
systemctl enable --now docker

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

say "Tailscale (private access; nothing is opened to the internet)"
if ! command -v tailscale >/dev/null; then
    curl -fsSL "https://pkgs.tailscale.com/stable/debian/${VERSION_CODENAME}.noarmor.gpg" \
        -o /usr/share/keyrings/tailscale-archive-keyring.gpg
    curl -fsSL "https://pkgs.tailscale.com/stable/debian/${VERSION_CODENAME}.tailscale-keyring.list" \
        -o /etc/apt/sources.list.d/tailscale.list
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
# Asked only while public SSH can be open: the firewall is off (a first run), or it has
# a rule for port 22. An active firewall without that rule has SSH closed already, and
# no answer may open it again (P15). Rules for 80 and 443 belong to the public-domain
# mode and are left alone.
if ! ufw status | grep -q 'Status: active' || ufw status | grep -qE '^22/tcp +ALLOW'; then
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
        ufw delete allow 22/tcp >/dev/null 2>&1 || true
        echo "public SSH is closed"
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
if [ ! -f "$ENV_FILE" ] && [ -n "${ENV_FROM:-}" ]; then
    [ -f "$ENV_FROM" ] || { echo "ENV_FROM=$ENV_FROM: no such file" >&2; exit 1; }
    umask 077
    # The saved file of another server: only the ids of the fah user are this server's.
    grep -vE '^FAH_[UG]ID=' "$ENV_FROM" > "$ENV_FILE"
    printf 'FAH_UID=%s\nFAH_GID=%s\n' "$(id -u "$APP_USER")" "$(id -g "$APP_USER")" >> "$ENV_FILE"
    chown root:root "$ENV_FILE"
    chmod 600 "$ENV_FILE"
    echo "wrote $ENV_FILE from $ENV_FROM"
elif [ ! -f "$ENV_FILE" ]; then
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
DEV_KEY=/root/.ssh/fah_dev_data
if [ ! -f "$DEV_KEY" ]; then
    mkdir -p /root/.ssh && chmod 700 /root/.ssh
    ssh-keygen -q -t ed25519 -N "" -C "fah-dev-data@$TS_HOSTNAME" -f "$DEV_KEY"
    echo "created $DEV_KEY"
else
    echo "$DEV_KEY exists, left unchanged"
fi

# The compose files of this server's mode, chosen as deploy/restore.sh does. With
# PUBLIC_DOMAIN set the public file belongs to every command: an `up` without it takes
# ports 80 and 443 from Caddy, and the public address stops answering (P15).
files=(-f deploy/docker-compose.yml)
PUBLIC_DOMAIN_SET="$(sed -n 's/^PUBLIC_DOMAIN=//p' "$ENV_FILE" | head -n 1)"
if [ -n "$PUBLIC_DOMAIN_SET" ]; then
    files+=(-f deploy/docker-compose.public.yml)
fi
DC="docker compose ${files[*]}"

if [ -n "$PUBLIC_DOMAIN_SET" ]; then
    say "HTTPS for the web app: Caddy's own certificate for $PUBLIC_DOMAIN_SET"
    echo "public-domain mode (PUBLIC_DOMAIN in deploy/.env): tailscale serve is left as it is,"
    echo "port 443 belongs to Caddy (deploy/README.md, \"Public domain\")"
    SITE_URL="https://$PUBLIC_DOMAIN_SET"
else
    say "HTTPS for the web app: tailscale serve -> Caddy on 127.0.0.1:${CADDY_PORT:-8080}"
    # Needs MagicDNS and HTTPS certificates turned on in the Tailscale admin console (DNS page).
    # The setting persists in tailscaled; running it again is harmless.
    if ! tailscale serve --bg --https=443 "http://127.0.0.1:${CADDY_PORT:-8080}"; then
        echo "tailscale serve failed: enable HTTPS certificates in the Tailscale admin console"
        echo "(DNS page), then run: tailscale serve --bg --https=443 http://127.0.0.1:${CADDY_PORT:-8080}"
    fi
    SITE_URL="https://$TS_HOSTNAME.<your-tailnet>.ts.net (tailscale serve status shows the URL)"
fi

cd "$APP_DIR"
if [ "${START:-yes}" = no ]; then
    say "Not started (START=no)"
    # A worker started on the empty database of a new server would collect into it, and
    # the restore replaces that database anyway (P15).
    cat <<EOF
Nothing was started. To bring a backup onto this server (docs/operations.md section 4):
  1. copy your backups into $APP_DIR/data/backups/, then: chown -R $APP_USER:$APP_USER $APP_DIR/data
  2. cd $APP_DIR && docker compose -f deploy/docker-compose.yml build
     docker compose -f deploy/docker-compose.yml up -d db
  3. bash deploy/restore.sh live <dump file name>     # starts everything when it is done
To start without a restore, run this script again without START=no.
EOF
else
    say "Start the stack"
    docker compose "${files[@]}" up -d --build
    docker compose "${files[@]}" ps
    cat <<EOF

Done. The worker polls every 3 minutes; the first snapshots appear within a few minutes.
Check it with:
  cd $APP_DIR && $DC exec worker fah status
The web app's admin account needs a first password (the user name is ADMIN_USERNAME, default admin):
  cd $APP_DIR && $DC run --rm --no-deps api fah set-password
  # paste the APP_PASSWORD_HASH line into $ENV_FILE, then:
  $DC up -d api
Then open $SITE_URL.
Add other users on the Users page or with: $DC exec worker fah users add <name>
EOF
fi

cat <<EOF

Reach this server from your tailnet as $TS_HOSTNAME ($TS_IP): ssh root@$TS_HOSTNAME
In the Tailscale admin console, turn off key expiry for this machine, or it drops
out of the tailnet when its key expires (180 days by default).
Update later with:
  cd $APP_DIR && git pull && $DC up -d --build

Optional, to publish the dev dataset: add this public key in the repository under
Settings > Deploy keys, with "Allow write access" ticked:
  $(cat "$DEV_KEY.pub")
then run: bash $APP_DIR/deploy/publish-dev-data.sh
EOF
