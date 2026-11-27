#!/usr/bin/env bash
# ========================================
# Backup Off-site Sync
# ========================================
# Uploads latest backup to S3 or rsyncs to a remote host.
# Run AFTER backup-db.sh (chain in cron or wrapper script).
#
# Usage:
#   ./scripts/backup-sync.sh
#
# Required env vars — pick ONE method:
#
#   S3 method:
#     S3_BUCKET          e.g. s3://mycompany-backups/myproject
#     (requires: aws cli configured)
#
#   Rsync method:
#     RSYNC_TARGET       e.g. backup@backup-host:/backups/myproject/
#     (requires: SSH key auth configured)
#
# Optional:
#   PROJECT_NAME       for path defaults
#   BACKUP_DIR         default: /srv/backups/${PROJECT_NAME}
#   LOG_FILE           default: /var/log/${PROJECT_NAME}-backup.log
#   SYNC_LATEST_ONLY   default: 1  (only upload newest .dump — set 0 for full mirror)
#   SLACK_WEBHOOK_URL  if set, posts failure alert
#
# Cron example (run 30 min after backup):
#   45 18 * * * /path/to/project/scripts/backup-sync.sh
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
LOG_FILE="${LOG_FILE:-/var/log/${PROJECT_NAME}-backup.log}"
SYNC_LATEST_ONLY="${SYNC_LATEST_ONLY:-1}"
HOST="$(hostname -s)"

alert_failure() {
    local msg="$1"
    echo "[$(date -Iseconds)] SYNC FAILED — $msg" | tee -a "$LOG_FILE" >&2
    if [[ -n "${SLACK_WEBHOOK_URL:-}" ]]; then
        curl -s -X POST -H 'Content-Type: application/json' \
            -d "{\"text\":\":rotating_light: ${PROJECT_NAME} off-site sync FAILED on ${HOST} — ${msg}\"}" \
            "$SLACK_WEBHOOK_URL" || true
    fi
}

trap 'alert_failure "unexpected error at line $LINENO"' ERR

if [[ ! -d "$BACKUP_DIR" ]]; then
    alert_failure "backup dir missing: $BACKUP_DIR"
    exit 1
fi

# Determine sync method
if [[ -n "${S3_BUCKET:-}" ]]; then
    METHOD="s3"
elif [[ -n "${RSYNC_TARGET:-}" ]]; then
    METHOD="rsync"
else
    alert_failure "neither S3_BUCKET nor RSYNC_TARGET set"
    exit 1
fi

{
    echo "[$(date -Iseconds)] sync start method=${METHOD}"

    if [[ "$SYNC_LATEST_ONLY" == "1" ]]; then
        LATEST="$(find "$BACKUP_DIR" -name "*.dump" -type f -printf '%T@ %p\n' 2>/dev/null | sort -n | tail -1 | cut -d' ' -f2-)"
        if [[ -z "$LATEST" ]]; then
            alert_failure "no .dump files in $BACKUP_DIR"
            exit 1
        fi

        case "$METHOD" in
            s3)
                aws s3 cp "$LATEST" "${S3_BUCKET}/$(basename "$LATEST")"
                [[ -f "${LATEST}.sha256" ]] && aws s3 cp "${LATEST}.sha256" "${S3_BUCKET}/$(basename "${LATEST}.sha256")"
                ;;
            rsync)
                rsync -az --timeout=300 "$LATEST" "$RSYNC_TARGET"
                [[ -f "${LATEST}.sha256" ]] && rsync -az --timeout=300 "${LATEST}.sha256" "$RSYNC_TARGET"
                ;;
        esac
        echo "[$(date -Iseconds)] synced $(basename "$LATEST")"
    else
        case "$METHOD" in
            s3)
                aws s3 sync "$BACKUP_DIR" "$S3_BUCKET" --exclude '*' --include '*.dump' --include '*.dump.sha256'
                ;;
            rsync)
                rsync -az --timeout=300 --include='*.dump' --include='*.dump.sha256' --exclude='*' "${BACKUP_DIR}/" "$RSYNC_TARGET"
                ;;
        esac
        echo "[$(date -Iseconds)] full mirror done"
    fi
} >> "$LOG_FILE" 2>&1
