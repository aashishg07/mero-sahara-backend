#!/usr/bin/env bash
# ========================================
# DB Backup — pg_dump custom format
# ========================================
# Nightly PostgreSQL/PostGIS backup from a running Docker container.
# Uses --format=custom + --compress=9 for smaller dumps and parallel restore.
#
# Usage:
#   ./scripts/backup-db.sh
#
# Config precedence (highest → lowest):
#   1. $ENV_FILE override    (ENV_FILE=/path/to/env ./backup-db.sh)
#   2. $PROJECT_ROOT/.env.backup
#   3. $PROJECT_ROOT/.env
#   4. Defaults in this file (below)
#
# Cron example (UTC server, NPT midnight = 18:15 UTC):
#   15 18 * * * /srv/myproject/scripts/backup-db.sh
# ========================================

set -euo pipefail
umask 077   # dumps contain DB data — restrict to owner rw only

# Resolve project root from script location (works under cron regardless of CWD)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_ROOT"

# Load env — priority: $ENV_FILE override → .env.backup → .env
ENV_FILE="${ENV_FILE:-}"
if [[ -z "$ENV_FILE" ]]; then
    if   [[ -f "$PROJECT_ROOT/.env.backup" ]]; then ENV_FILE="$PROJECT_ROOT/.env.backup"
    elif [[ -f "$PROJECT_ROOT/.env" ]];        then ENV_FILE="$PROJECT_ROOT/.env"
    fi
fi
[[ -n "$ENV_FILE" && -f "$ENV_FILE" ]] && set -a && source "$ENV_FILE" && set +a

# ========================================
# CONFIG — env vars override, else defaults below apply
# ========================================

# REQUIRED — Docker container name of the postgres service
# Check with: docker ps | grep db
DB_CONTAINER="${DB_CONTAINER:-myproject-db-1}"

# REQUIRED — project identifier (used for log file naming + lock scope)
PROJECT_NAME="${PROJECT_NAME:-myproject}"

# Root for all backup artifacts.
BACKUP_ROOT="${BACKUP_ROOT:-/srv/backup}"

# Where dumps get written. Directory created if missing.
BACKUP_DIR="${BACKUP_DIR:-${BACKUP_ROOT}/backup_dump}"

# How many days of dumps to keep. Older files pruned each run.
RETENTION_DAYS="${RETENTION_DAYS:-14}"

# Log file for this script.
LOG_FILE="${LOG_FILE:-${BACKUP_ROOT}/logs/${PROJECT_NAME}-backup.log}"

# Optional — Slack incoming webhook URL for failure alerts.
# Empty = disabled.
SLACK_WEBHOOK_URL="${SLACK_WEBHOOK_URL:-}"

# Optional — override auto-detected DB user/name.
# Empty = auto-read from container's POSTGRES_USER / POSTGRES_DB env.
POSTGRES_USER_OVERRIDE="${POSTGRES_USER_OVERRIDE:-}"
POSTGRES_DB_OVERRIDE="${POSTGRES_DB_OVERRIDE:-}"

# Minimum free disk space (MB) required in BACKUP_DIR before dump starts.
MIN_FREE_MB="${MIN_FREE_MB:-1024}"

# ========================================
# END CONFIG — no edits needed below
# ========================================

# Prevent concurrent runs (manual + cron collision).
# Lock path is project-scoped to allow multi-project on same host.
LOCK_FILE="/tmp/backup_db_${PROJECT_NAME}.lock"
exec 200>"$LOCK_FILE"
if ! flock -n 200; then
    echo "[$(date -Iseconds)] another backup already running for ${PROJECT_NAME} — exiting" >&2
    exit 1
fi

STAMP="$(date +%Y%m%d_%H%M%S)"
HOST="$(hostname -s)"

alert_failure() {
    local msg="$1"
    # stdout is already teed to $LOG_FILE via exec below — plain echo suffices
    echo "[$(date -Iseconds)] FAILED — $msg" >&2
    if [[ -n "$SLACK_WEBHOOK_URL" ]]; then
        curl -s --max-time 10 --connect-timeout 5 \
            -X POST -H 'Content-Type: application/json' \
            -d "{\"text\":\":rotating_light: ${PROJECT_NAME} backup FAILED on ${HOST} at $(date -Iseconds) — ${msg}\"}" \
            "$SLACK_WEBHOOK_URL" || true
    fi
}

trap 'alert_failure "unexpected error at line $LINENO"' ERR

mkdir -p "$BACKUP_DIR" "$(dirname "$LOG_FILE")"

# Log file — fall back to /tmp if primary not writable
if ! touch "$LOG_FILE" 2>/dev/null; then
    LOG_FILE="/tmp/${PROJECT_NAME}-backup.log"
    touch "$LOG_FILE"
    echo "WARNING: primary log not writable, fell back to $LOG_FILE" >&2
fi

# Pre-flight: container running?
if ! docker ps --format '{{.Names}}' | grep -q "^${DB_CONTAINER}$"; then
    alert_failure "container ${DB_CONTAINER} not running"
    exit 1
fi

# Pre-flight: enough disk space?
FREE_MB=$(df -Pm "$BACKUP_DIR" | awk 'NR==2 {print $4}')
if (( FREE_MB < MIN_FREE_MB )); then
    alert_failure "low disk space: ${FREE_MB}MB free in $BACKUP_DIR (need ${MIN_FREE_MB}MB)"
    exit 1
fi

# Resolve DB user + name (override or auto-read from container env)
POSTGRES_USER="${POSTGRES_USER_OVERRIDE:-$(docker exec "$DB_CONTAINER" printenv POSTGRES_USER)}"
POSTGRES_DB="${POSTGRES_DB_OVERRIDE:-$(docker exec "$DB_CONTAINER" printenv POSTGRES_DB)}"

if [[ -z "$POSTGRES_USER" || -z "$POSTGRES_DB" ]]; then
    alert_failure "POSTGRES_USER or POSTGRES_DB not resolvable from container"
    exit 1
fi

OUT="${BACKUP_DIR}/${POSTGRES_DB}_${HOST}_${STAMP}.dump"

# All output → console AND log (tee). Works under both interactive and cron.
exec > >(tee -a "$LOG_FILE") 2>&1

echo "========================================"
echo "[$(date -Iseconds)] backup start"
echo "  container:  $DB_CONTAINER"
echo "  host:       $HOST"
echo "  db:         $POSTGRES_DB"
echo "  user:       $POSTGRES_USER"
echo "  out:        $OUT"
echo "  retention:  ${RETENTION_DAYS}d"
echo "========================================"

# NOTE: no -t flag (would inject \r\n and corrupt binary dump in cron)
# stderr filter drops only very-noisy "reading" lines. All warnings/errors pass through.
docker exec "$DB_CONTAINER" pg_dump \
    -U "$POSTGRES_USER" \
    -d "$POSTGRES_DB" \
    --format=custom \
    --compress=9 \
    --no-owner \
    --no-privileges \
    --verbose \
    2> >(grep -v '^pg_dump: reading' >&2) \
    > "$OUT"

if [[ ! -s "$OUT" ]]; then
    alert_failure "dump file empty: $OUT"
    exit 1
fi

# Integrity check — pg_restore reads dump header/TOC.
# Corrupt or truncated dump fails here.
if ! docker exec -i "$DB_CONTAINER" pg_restore --list < "$OUT" > /dev/null 2>&1; then
    alert_failure "dump file corrupt or unreadable: $OUT"
    exit 1
fi
echo "[$(date -Iseconds)] integrity check passed"

# Checksum for offline verification
sha256sum "$OUT" > "${OUT}.sha256"
echo "[$(date -Iseconds)] checksum written → ${OUT}.sha256"

SIZE=$(du -h "$OUT" | cut -f1)
echo "[$(date -Iseconds)] backup done size=$SIZE"

# Prune old dumps + their checksums
PRUNED=$(find "$BACKUP_DIR" -name "*.dump"        -mtime "+${RETENTION_DAYS}" -print -delete | wc -l)
find "$BACKUP_DIR" -name "*.dump.sha256" -mtime "+${RETENTION_DAYS}" -delete
echo "[$(date -Iseconds)] retention: pruned ${PRUNED} file(s) older than ${RETENTION_DAYS}d"

echo "========================================"
echo "[$(date -Iseconds)] backup complete"
echo "========================================"
