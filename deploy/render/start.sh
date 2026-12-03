#!/bin/bash
# Render start command (see render.yaml). Runs on every boot, including each
# wake-up from free-tier sleep, so every step here must be idempotent.
set -euo pipefail
cd /code

echo "Running migrations..."
python3 manage.py migrate --noinput

echo "Collecting static files..."
python3 manage.py collectstatic --noinput

# Same step deploy/oracle/deploy-backend.sh runs on every deploy.
echo "Seeding catalog..."
python3 manage.py seed_catalog

exec /usr/local/bin/uwsgi --ini deploy/render/uwsgi.render.ini
