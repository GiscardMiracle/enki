#!/usr/bin/env bash
# Idempotent install/update on Ubuntu, next to Agora. From the repo root:  sudo bash deploy/install.sh
set -euo pipefail

DIR=/opt/enki
[ "$(id -u)" -eq 0 ] || { echo "run with sudo"; exit 1; }

apt-get update -qq
apt-get install -y -qq git curl openssl rsync >/dev/null
command -v node >/dev/null || { curl -fsSL https://deb.nodesource.com/setup_22.x | bash - >/dev/null && apt-get install -y -qq nodejs >/dev/null; }

id enki >/dev/null 2>&1 || useradd --system --create-home --shell /bin/bash enki

mkdir -p "$DIR"
if [ "$(realpath .)" != "$DIR" ]; then
    rsync -a --delete --exclude .git --exclude node_modules --exclude .venv --exclude data --exclude .env --exclude web/dist ./ "$DIR/"
fi
chown -R enki:enki "$DIR"

sudo -iu enki bash -c 'command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh'
sudo -iu enki bash -c "cd $DIR && ~/.local/bin/uv sync --frozen --no-dev 2>/dev/null || ~/.local/bin/uv sync --no-dev"
sudo -iu enki bash -c "cd $DIR/web && npm ci --no-audit --no-fund && npm run build"

if [ ! -f "$DIR/.env" ]; then
    cp "$DIR/.env.example" "$DIR/.env"
    sed -i "s/^ENKI_SECRET=.*/ENKI_SECRET=$(openssl rand -hex 32)/; s/^ENKI_OWNER_PASSWORD=.*/ENKI_OWNER_PASSWORD=$(openssl rand -base64 15)/" "$DIR/.env"
    chown enki:enki "$DIR/.env"; chmod 600 "$DIR/.env"
    echo ">> created $DIR/.env: set ENKI_OWNER_EMAIL / ENKI_OWNER_NAME, then re-run this script"
    exit 0
fi

cp "$DIR/deploy/enki.service" /etc/systemd/system/enki.service
systemctl daemon-reload
systemctl enable enki >/dev/null
systemctl restart enki
echo ">> ENKI running on 127.0.0.1:8090 — add deploy/Caddyfile to Caddy and reload it"
