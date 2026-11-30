#!/usr/bin/env bash
# Build the web dashboard and upload it to the Oracle server.
#
#   SERVER=ubuntu@<public-ip> DOMAIN=merosahara.duckdns.org deploy/oracle/deploy-frontend.sh
#
# FRONTEND_DIR defaults to ../mero-sahara-frontend (next to this repo).
# The dashboard calls the API on the same domain (/api/v1), so no build-time
# URL is needed.
set -euo pipefail

: "${SERVER:?Set SERVER, e.g. SERVER=ubuntu@140.238.1.2}"
SSH_OPTS="${SSH_OPTS:-}"
HERE="$(cd "$(dirname "$0")/../.." && pwd)"
FRONTEND_DIR="${FRONTEND_DIR:-$HERE/../mero-sahara-frontend}"

cd "$FRONTEND_DIR"
echo "==> Building $FRONTEND_DIR"
pnpm install --frozen-lockfile
pnpm build

echo "==> Uploading dist/ to $SERVER:/srv/merosahara/frontend/dist"
rsync -az --delete -e "ssh $SSH_OPTS" dist/ "$SERVER:/srv/merosahara/frontend/dist/"
echo "==> Done: https://${DOMAIN:-your-domain}"
