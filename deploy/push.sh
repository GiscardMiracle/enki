#!/usr/bin/env bash
# Builds the frontend locally and sends the release to the server (no Node needed there).
#   ENKI_DEPLOY_HOST=user@host [ENKI_DEPLOY_SSH_KEY=~/.ssh/key.pem] bash deploy/push.sh
# Then on the server:  cd ~/enki-release && sudo bash deploy/install.sh
set -euo pipefail
: "${ENKI_DEPLOY_HOST:?set ENKI_DEPLOY_HOST=user@host}"
SSH=(ssh); [ -n "${ENKI_DEPLOY_SSH_KEY:-}" ] && SSH+=(-i "$ENKI_DEPLOY_SSH_KEY")

cd "$(dirname "$0")/.."
(cd web && npm ci --no-audit --no-fund && npm run build)

# Only what is committed, plus the freshly built frontend.
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
git archive HEAD | tar -x -C "$tmp"
cp -r web/dist "$tmp/web/dist"
rsync -az --delete -e "${SSH[*]}" "$tmp/" "$ENKI_DEPLOY_HOST:enki-release/"
echo ">> release sent. On the server: cd ~/enki-release && sudo bash deploy/install.sh"
