#!/bin/bash
set -euo pipefail

POSTGRES_HOST="${POSTGRES_HOST:-db}"
POSTGRES_PORT="${POSTGRES_PORT:-5432}"
POSTGRES_USER="${POSTGRES_USER:-postgres}"

echo "=========================================="
echo "DEV ENTRYPOINT"
echo "=========================================="

wait_for_db() {
    local max_retries=30
    local retry_interval=2
    echo "Waiting for PostgreSQL at ${POSTGRES_HOST}:${POSTGRES_PORT}..."
    for ((i=1; i<=max_retries; i++)); do
        if pg_isready -h "${POSTGRES_HOST}" -p "${POSTGRES_PORT}" -U "${POSTGRES_USER}" >/dev/null 2>&1; then
            echo "PostgreSQL ready."
            return 0
        fi
        echo "  Attempt $i/$max_retries — retrying in ${retry_interval}s..."
        sleep $retry_interval
    done
    echo "Timed out waiting for PostgreSQL."
    exit 1
}

wait_for_obj_storage() {
    local max_retries=30
    local retry_interval=5
    local endpoint="${MINIO_ENDPOINT:-http://minio:9000}"
    echo "Waiting for MinIO at ${endpoint}..."
    for ((i=1; i<=max_retries; i++)); do
        if curl --silent --max-time 5 -I "${endpoint}" >/dev/null 2>&1; then
            echo "MinIO ready."
            return 0
        fi
        echo "  Attempt $i/$max_retries — retrying in ${retry_interval}s..."
        sleep ${retry_interval}
    done
    echo "Timed out waiting for MinIO."
    exit 1
}

wait_for_db

# collectstatic writes to MinIO when STATIC_STORAGE=s3, so the bucket has to be
# reachable first. With the default STATIC_STORAGE=local it writes to a mounted
# volume and MinIO is irrelevant to this step — but media still needs it, so
# wait whenever MinIO is the object store.
if [[ "${OBJECT_STORAGE:-}" == "MINIO" ]]; then
    wait_for_obj_storage
fi

# Required even though this is the "dev" entrypoint: docker-compose.dev.yml
# runs web under uWSGI, which does not serve static itself. (The laptop compose
# file uses runserver, which does — that is why this gap went unnoticed.)
echo "Collecting static files..."
python3 manage.py collectstatic --noinput

echo "Running migrations..."
python3 manage.py migrate --noinput

echo "Dev setup complete."
echo "=========================================="

exec "$@"
