#!/usr/bin/env bash
# Deploy the backend from your laptop to the Oracle server.
#
#   SERVER=ubuntu@<public-ip> DOMAIN=merosahara.duckdns.org deploy/oracle/deploy-backend.sh
#
# Run from the backend repo root. Copies the code (not your local .env, data or
# git history), uploads the Firebase key once, builds the images on the server
# (arm64) and restarts the stack. Migrations and collectstatic run in the web
# container's entrypoint. Safe to re-run for every release.
set -euo pipefail

: "${SERVER:?Set SERVER, e.g. SERVER=ubuntu@140.238.1.2}"
: "${DOMAIN:?Set DOMAIN, e.g. DOMAIN=merosahara.duckdns.org}"
SSH_OPTS="${SSH_OPTS:-}"
REMOTE=/srv/merosahara/backend
COMPOSE="docker compose -f docker-compose.yml -f deploy/oracle/docker-compose.oracle.yml"

cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
[ -f manage.py ] || { echo "Run this from the backend repo root."; exit 1; }

echo "==> Uploading code to $SERVER:$REMOTE"
# Server-only folders (data, secrets, .env) are excluded, so --delete never
# touches them.
rsync -az --delete -e "ssh $SSH_OPTS" \
    --exclude '.git/' --exclude '.env' --exclude '.env.*' \
    --exclude 'secrets/' --exclude 'DockerData/' \
    --exclude 'static/' --exclude 'media/' --exclude 'logs/' \
    --exclude 'postgres_data/' --exclude 'redis_data/' --exclude 'minio_data/' \
    --exclude '__pycache__/' --exclude '*.pyc' --exclude '.pytest_cache/' --exclude '.ruff_cache/' \
    --exclude 'node_modules/' \
    --exclude '/Dockerfile' --exclude '/docker-compose.yml' --exclude '/entrypoint.sh' \
    ./ "$SERVER:$REMOTE/"

echo "==> Firebase key"
if ssh $SSH_OPTS "$SERVER" "test -f $REMOTE/secrets/firebase-service-account.json"; then
    echo "   already on the server"
elif [ -f secrets/firebase-service-account.json ]; then
    scp $SSH_OPTS secrets/firebase-service-account.json "$SERVER:$REMOTE/secrets/"
    ssh $SSH_OPTS "$SERVER" "chmod 600 $REMOTE/secrets/firebase-service-account.json"
    echo "   uploaded"
else
    echo "   WARNING: secrets/firebase-service-account.json not found locally — push notifications will be off"
fi

echo "==> Building and starting on the server"
ssh $SSH_OPTS "$SERVER" bash -s <<EOF
set -euo pipefail
cd $REMOTE

if [ ! -f .env ]; then
    sed "s/__DOMAIN__/$DOMAIN/g" deploy/oracle/env.oracle.sample > .env
    chmod 600 .env
    echo
    echo "First deploy: created $REMOTE/.env from the template."
    echo "Edit it now (replace every CHANGE-ME), then run this script again:"
    echo "    ssh $SERVER nano $REMOTE/.env"
    exit 3
fi
if grep -q 'CHANGE-ME' .env; then
    echo "$REMOTE/.env still has CHANGE-ME values:"; grep -n 'CHANGE-ME' .env; exit 3
fi

# Production copies of the template files (see deploy/README.md).
cp deploy/docker/docker-compose.prod.build.yml docker-compose.yml
cp deploy/docker/Dockerfile Dockerfile
cp deploy/docker/entrypoint.prod.sh entrypoint.sh
chmod +x entrypoint.sh

$COMPOSE up -d --build --remove-orphans

echo "Waiting for the API to become healthy..."
for i in \$(seq 1 60); do
    if curl -fsS -H "Host: \$(grep ^DJANGO_SERVERNAME= .env | cut -d= -f2)" \
        http://127.0.0.1:\$(grep ^NGINX_EXPOSE_PORT= .env | cut -d= -f2)/health/ready/ >/dev/null 2>&1; then
        echo "API is up."; break
    fi
    sleep 5
    [ \$i -eq 60 ] && { echo "API did not become healthy — check: $COMPOSE logs web"; exit 1; }
done

# Idempotent: service areas, categories, services, expense categories (no prices).
$COMPOSE exec -T web python manage.py seed_catalog
$COMPOSE ps
docker image prune -f >/dev/null
EOF
echo "==> Backend deployed: https://$DOMAIN/api/v1/"
