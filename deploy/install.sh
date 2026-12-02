#!/usr/bin/env bash
# Idempotent install/update on Ubuntu, next to Agora. From a release folder (see deploy/push.sh):
#   sudo bash deploy/install.sh
# The frontend must already be built (web/dist): the server needs no Node.
set -euo pipefail

DIR=/opt/enki
SRC=$(realpath "$(dirname "$0")/..")
[ "$(id -u)" -eq 0 ] || { echo "run with sudo"; exit 1; }
[ -f "$SRC/web/dist/index.html" ] || { echo "web/dist is missing: build the frontend first (deploy/push.sh does it)"; exit 1; }

apt-get install -y -qq curl openssl rsync >/dev/null
id enki >/dev/null 2>&1 || useradd --system --create-home --shell /bin/bash enki

mkdir -p "$DIR"
rsync -a --delete --exclude .venv --exclude data --exclude .env "$SRC/" "$DIR/"
mkdir -p "$DIR/data"
chown -R enki:enki "$DIR"
chmod 700 "$DIR/data"

# uv brings its own Python 3.12, whatever the system Python is.
sudo -iu enki bash -c 'command -v uv >/dev/null || [ -x ~/.local/bin/uv ] || curl -LsSf https://astral.sh/uv/install.sh | sh'
sudo -iu enki bash -c "cd $DIR && ~/.local/bin/uv sync --frozen --no-dev --python 3.12 -q"

if [ ! -f "$DIR/.env" ]; then
    cp "$DIR/.env.example" "$DIR/.env"
    sed -i "s/^ENKI_SECRET=.*/ENKI_SECRET=$(openssl rand -hex 32)/; s/^ENKI_AGORA_SECRET=.*/ENKI_AGORA_SECRET=$(openssl rand -hex 32)/" "$DIR/.env"
    chown enki:enki "$DIR/.env"; chmod 600 "$DIR/.env"
    echo ">> created $DIR/.env: fill ENKI_BASE_URL, the ENKI_OWNER_* and ENKI_GITHUB_* values (sudo nano $DIR/.env), then re-run"
    exit 0
fi

# Exam room compiler: the service starts sandbox containers, so it needs Docker (only when an image is set).
if grep -qE '^ENKI_RUN_IMAGE=.+' "$DIR/.env"; then
    command -v docker >/dev/null || { echo "ENKI_RUN_IMAGE is set but Docker is not installed"; exit 1; }
    usermod -aG docker enki
    image=$(grep -E '^ENKI_RUN_IMAGE=' "$DIR/.env" | cut -d= -f2-)
    docker image inspect "$image" >/dev/null 2>&1 || echo ">> warning: the image $image is not on this server (docker pull or build it)"
fi

cp "$DIR/deploy/enki.service" /etc/systemd/system/enki.service
systemctl daemon-reload
systemctl enable enki >/dev/null
systemctl restart enki
# Startup takes a few seconds (database, background workers): wait up to 30 s.
for _ in $(seq 30); do
    if curl -fsS http://127.0.0.1:8090/api/health >/dev/null 2>&1; then
        echo ">> ENKI is running on 127.0.0.1:8090"
        exit 0
    fi
    sleep 1
done
echo ">> ENKI did not answer within 30 s:"; journalctl -u enki -n 30 --no-pager; exit 1
