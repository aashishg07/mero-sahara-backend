#!/usr/bin/env bash
# Nightly backup on the server: database dump + uploaded files.
#
# Install (on the server, once):
#   chmod +x /srv/merosahara/backend/deploy/oracle/backup.sh
#   (crontab -l 2>/dev/null; echo '30 2 * * * /srv/merosahara/backend/deploy/oracle/backup.sh >> /srv/merosahara/backups/backup.log 2>&1') | crontab -
#
# Keeps 14 daily copies in /srv/merosahara/backups. These live on the same
# disk as the data — also copy them off the server now and then (see README).
set -euo pipefail

APP=/srv/merosahara/backend
OUT=/srv/merosahara/backups
KEEP_DAYS=14
STAMP=$(date +%F-%H%M)
cd "$APP"
# Read just what we need (.env is a docker env file, not a shell script).
envget() { grep -E "^$1=" .env | tail -n1 | cut -d= -f2-; }
POSTGRES_USER=$(envget POSTGRES_USER)
POSTGRES_DB=$(envget POSTGRES_DB)
COMPOSE="docker compose -f docker-compose.yml -f deploy/oracle/docker-compose.oracle.yml"

$COMPOSE exec -T db pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc >"$OUT/db-$STAMP.dump"
# MinIO files are owned by root inside the volume; tar them from a container.
docker run --rm -v "$APP/minio_data:/data:ro" -v "$OUT:/out" alpine \
    tar -czf "/out/files-$STAMP.tar.gz" -C /data .
find "$OUT" -name 'db-*.dump' -mtime +$KEEP_DAYS -delete
find "$OUT" -name 'files-*.tar.gz' -mtime +$KEEP_DAYS -delete
echo "$(date -Is) backup ok: db-$STAMP.dump files-$STAMP.tar.gz"
