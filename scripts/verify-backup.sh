#!/usr/bin/env bash
# ========================================
# Backup Restore Verification
# ========================================
# Restores a backup into a throwaway PostgreSQL/PostGIS container
# and runs sanity queries. Untested backup = no backup.
#
# Usage:
#   ./scripts/verify-backup.sh [backup-file.dump]
#   (if no arg, picks newest .dump in BACKUP_DIR)
#
# Optional env vars:
#   PROJECT_NAME       for path defaults
#   BACKUP_DIR         default: /srv/backups/${PROJECT_NAME}
#   VERIFY_IMAGE       default: postgis/postgis:15-3.3
#   VERIFY_TABLES      space-separated table names to COUNT sanity-check
#                      default: "auth_user"
#   LOG_FILE           default: /var/log/${PROJECT_NAME}-backup.log
#   SLACK_WEBHOOK_URL  if set, posts failure alert
#
# Cron example (monthly, first day 02:00):
#   0 2 1 * * /path/to/project/scripts/verify-backup.sh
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

: "${PROJECT_NAME:?PROJECT_NAME not set}"
BACKUP_DIR="${BACKUP_DIR:-/srv/backups/${PROJECT_NAME}}"
VERIFY_IMAGE="${VERIFY_IMAGE:-postgis/postgis:15-3.3}"
VERIFY_TABLES="${VERIFY_TABLES:-auth_user}"
LOG_FILE="${LOG_FILE:-/var/log/${PROJECT_NAME}-backup.log}"

CONTAINER="verify-${PROJECT_NAME}-$$"
HOST="$(hostname -s)"

alert_failure() {
    local msg="$1"
    echo "[$(date -Iseconds)] VERIFY FAILED — $msg" | tee -a "$LOG_FILE" >&2
    if [[ -n "${SLACK_WEBHOOK_URL:-}" ]]; then
        curl -s -X POST -H 'Content-Type: application/json' \
            -d "{\"text\":\":rotating_light: ${PROJECT_NAME} backup verify FAILED on ${HOST} — ${msg}\"}" \
            "$SLACK_WEBHOOK_URL" || true
    fi
}

cleanup() {
    docker rm -f "$CONTAINER" > /dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'alert_failure "unexpected error at line $LINENO"' ERR

# Pick backup file
if [[ $# -eq 1 ]]; then
    BACKUP="$1"
else
    BACKUP="$(find "$BACKUP_DIR" -name "*.dump" -type f -printf '%T@ %p\n' 2>/dev/null | sort -n | tail -1 | cut -d' ' -f2-)"
fi

if [[ -z "$BACKUP" || ! -f "$BACKUP" ]]; then
    alert_failure "no valid backup file found"
    exit 1
fi

# Verify checksum if present
if [[ -f "${BACKUP}.sha256" ]]; then
    (cd "$(dirname "$BACKUP")" && sha256sum -c "$(basename "$BACKUP").sha256") || {
        alert_failure "checksum mismatch on $BACKUP"
        exit 1
    }
fi

{
    echo "[$(date -Iseconds)] verify start file=$BACKUP"

    # Spin up throwaway container
    docker run -d --name "$CONTAINER" \
        -e POSTGRES_PASSWORD=verify \
        -e POSTGRES_USER=verify \
        -e POSTGRES_DB=verify \
        "$VERIFY_IMAGE" > /dev/null

    # Wait for ready (max 60s)
    for i in {1..60}; do
        if docker exec "$CONTAINER" pg_isready -U verify > /dev/null 2>&1; then
            break
        fi
        sleep 1
        [[ $i -eq 60 ]] && { alert_failure "container not ready in 60s"; exit 1; }
    done

    # Enable PostGIS
    docker exec "$CONTAINER" psql -U verify -d verify -c "CREATE EXTENSION IF NOT EXISTS postgis;" > /dev/null

    # Restore
    cat "$BACKUP" | docker exec -i "$CONTAINER" pg_restore \
        -U verify \
        -d verify \
        --no-owner \
        --no-privileges \
        --jobs=2 \
        --exit-on-error

    # Sanity-check row counts on specified tables
    for TABLE in $VERIFY_TABLES; do
        COUNT=$(docker exec "$CONTAINER" psql -U verify -d verify -tAc "SELECT COUNT(*) FROM ${TABLE};" 2>/dev/null || echo "ERROR")
        if [[ "$COUNT" == "ERROR" ]]; then
            alert_failure "table $TABLE missing in restored DB"
            exit 1
        fi
        echo "[$(date -Iseconds)] table=${TABLE} rows=${COUNT}"
    done

    echo "[$(date -Iseconds)] verify OK"
} >> "$LOG_FILE" 2>&1
