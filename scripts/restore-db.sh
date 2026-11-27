#!/usr/bin/env bash
# ========================================
# DB Restore — pg_restore custom format
# ========================================
# Drops target DB, recreates, restores from a .dump file. DESTRUCTIVE.
# Uses parallel restore (--jobs) — set RESTORE_JOBS to match CPU count.
#
# Usage:
#   ./scripts/restore-db.sh <backup-file.dump>
#
# Required env vars:
#   DB_CONTAINER       e.g. myproject-db-1
#
# Optional env vars:
#   RESTORE_JOBS       default: 4  (parallel jobs)
# ========================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_ROOT"

ENV_FILE="${ENV_FILE:-}"
if [[ -z "$ENV_FILE" ]]; then
    if   [[ -f "$PROJECT_ROOT/.env.backup" ]]; then ENV_FILE="$PROJECT_ROOT/.env.backup"
    elif [[ -f "$PROJECT_ROOT/.env" ]];        then ENV_FILE="$PROJECT_ROOT/.env"
    fi
fi
[[ -n "$ENV_FILE" && -f "$ENV_FILE" ]] && set -a && source "$ENV_FILE" && set +a

: "${DB_CONTAINER:?DB_CONTAINER not set}"
RESTORE_JOBS="${RESTORE_JOBS:-4}"

if [[ $# -ne 1 ]]; then
    echo "Usage: $0 <backup-file.dump>"
    echo ""
    echo "Available backups in ${BACKUP_DIR:-/srv/backups}:"
    ls -lh "${BACKUP_DIR:-/srv/backups}"/**/*.dump 2>/dev/null | tail -10 || echo "  (none found)"
    exit 1
fi

BACKUP="$1"

if [[ ! -f "$BACKUP" ]]; then
    echo "ERROR: file not found: $BACKUP" >&2
    exit 1
fi

# Verify checksum if present
if [[ -f "${BACKUP}.sha256" ]]; then
    echo "Verifying checksum..."
    (cd "$(dirname "$BACKUP")" && sha256sum -c "$(basename "$BACKUP").sha256") || {
        echo "ERROR: checksum mismatch — backup corrupted"
        exit 1
    }
fi

if ! docker ps --format '{{.Names}}' | grep -q "^${DB_CONTAINER}$"; then
    echo "ERROR: container ${DB_CONTAINER} not running" >&2
    exit 1
fi

POSTGRES_USER="$(docker exec "$DB_CONTAINER" printenv POSTGRES_USER)"
POSTGRES_DB="$(docker exec "$DB_CONTAINER" printenv POSTGRES_DB)"

echo ""
echo "!!! WARNING — DESTRUCTIVE OPERATION !!!"
echo "About to DROP and RECREATE database: $POSTGRES_DB"
echo "In container: $DB_CONTAINER"
echo "From backup:  $BACKUP"
echo ""
read -p "Type 'yes' to continue: " confirm
[[ "$confirm" == "yes" ]] || { echo "Aborted."; exit 1; }

echo "Terminating active connections..."
docker exec "$DB_CONTAINER" psql -U "$POSTGRES_USER" -d postgres -c "
  SELECT pg_terminate_backend(pid)
  FROM pg_stat_activity
  WHERE datname = '$POSTGRES_DB' AND pid <> pg_backend_pid();
" > /dev/null

echo "Dropping database..."
docker exec "$DB_CONTAINER" psql -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE IF EXISTS $POSTGRES_DB;"

echo "Creating database..."
docker exec "$DB_CONTAINER" psql -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE $POSTGRES_DB OWNER $POSTGRES_USER;"

echo "Enabling PostGIS extension..."
docker exec "$DB_CONTAINER" psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "CREATE EXTENSION IF NOT EXISTS postgis;"

echo "Restoring (parallel jobs=${RESTORE_JOBS})..."
cat "$BACKUP" | docker exec -i "$DB_CONTAINER" pg_restore \
    -U "$POSTGRES_USER" \
    -d "$POSTGRES_DB" \
    --no-owner \
    --no-privileges \
    --jobs="$RESTORE_JOBS" \
    --exit-on-error

echo ""
echo "Restore complete."
