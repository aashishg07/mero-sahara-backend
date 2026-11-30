# Deploy

All files needed to run project on dev or production server.

**Mero Sahara on Oracle Cloud (free) with a free DuckDNS domain:** follow [`oracle/README.md`](oracle/README.md) — it uses the files below plus the `oracle/` scripts.
Nothing here runs directly — copy (or use `scripts/setup.sh` /
`scripts/setup-local.sh`) to root first.

---

## Folder Structure

```
deploy/
├── docker/
│   ├── Dockerfile                     → copy to root as Dockerfile
│   ├── docker-compose.local.yml       → copy to root as docker-compose.yml (laptop; runserver instead of uWSGI, no nginx service)
│   ├── docker-compose.dev.yml         → copy to root as docker-compose.yml (dev/staging server)
│   ├── docker-compose.prod.yml        → copy to root as docker-compose.yml (production, pulls prebuilt image from ${ECR_REPOSITORY_URL}:${IMAGE_TAG})
│   ├── docker-compose.prod.build.yml  → copy to root as docker-compose.yml (production, no registry — builds web/worker/beat from Dockerfile on the server)
│   ├── entrypoint.dev.sh              → copy to root as entrypoint.sh
│   └── entrypoint.prod.sh             → copy to root as entrypoint.sh
├── uwsgi/
│   ├── uwsgi.dev.ini                  → copy to root uwsgi/uwsgi.dev.ini
│   └── uwsgi.prod.ini                 → copy to root uwsgi/uwsgi.prod.ini
├── dependencies/
│   ├── requirements.txt               → used directly by Dockerfile (not copied to root)
│   └── apt_requirements_gis.txt       → GDAL/GEOS/PROJ system deps for PostGIS, used by Dockerfile
├── env/
│   ├── .env.dev.sample                → copy to root as .env (dev server)
│   ├── .env.prod.sample               → copy to root as .env (production)
│   └── .env.backup.sample             → copy to root as .env.backup (backup script overrides, optional)
├── backup/
│   └── scripts/
│       └── backup_db.sh               → copy to root as scripts/backup-db.sh (source of truth for the backup script)
└── nginx_host/
    ├── conf.same-domain-devserver.sample  → host-level nginx (SSL via Certbot), NOT copied —
    ├── conf.same-domain-dist.sample          adapt one of these and install it to
    └── conf.split-domain.sample              /etc/nginx/sites-available/
```

All root-level copies are gitignored: `Dockerfile`, `docker-compose.yml`, `entrypoint.sh`, `.env`, `.env.*`. `uwsgi/uwsgi.*.ini` and `scripts/backup-db.sh` stay tracked (used directly, not renamed).

`docker-compose.prod.yml` vs `docker-compose.prod.build.yml`: identical resource limits/healthchecks — only `web`/`worker`/`beat` differ, `image: ${ECR_REPOSITORY_URL}:${IMAGE_TAG}` vs `build: {context: ., dockerfile: Dockerfile}`. Use `.build.yml` when there's no image registry/CI pipeline — the server builds the image itself on `docker compose up -d --build`.

---

## Pre-run Steps

Automated (recommended) — picks env, copies files, prompts to edit `.env`:

```bash
./scripts/setup-local.sh        # laptop dev (fully automated: up, migrate, superuser)
./scripts/setup.sh dev          # dev/staging server
./scripts/setup.sh production   # production server
./scripts/setup.sh              # reads PROJECT_ENVIRONMENT from an existing .env, else prompts
```

Manual equivalent. The compose file has three variants (`local`, `dev`, `prod`);
the entrypoint and uwsgi ini have only two (`dev`, `prod`) — laptop setups reuse
the `dev` entrypoint and need no uwsgi ini at all, since
`docker-compose.local.yml` runs `runserver`.

```bash
cp deploy/docker/Dockerfile .
cp deploy/docker/docker-compose.<local|dev|prod>.yml docker-compose.yml
cp deploy/docker/entrypoint.<dev|prod>.sh entrypoint.sh && chmod +x entrypoint.sh
mkdir -p uwsgi && cp deploy/uwsgi/uwsgi.<dev|prod>.ini uwsgi/   # servers only
cp deploy/env/.env.<dev|prod>.sample .env
# edit .env — SECRET_KEY, DB passwords, domain, MinIO credentials
```

Then:

```bash
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
```

`migrate` and `collectstatic` run from `entrypoint.sh` on container start — no
manual step needed.

---

## Environment Variables

| Variable | Description |
|----------|--------------|
| `SECRET_KEY` | Django secret key |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | Database credentials |
| `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` | MinIO admin credentials |
| `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY` | MinIO bucket credentials |
| `MINIO_BUCKET_NAME` | Bucket name — also a **URL path segment**, see below |
| `MINIO_PUBLIC_ENDPOINT` | Browser-facing MinIO origin; presigned URLs are signed against it. Unset → derived from `DJANGO_SERVERNAME` + the internal port. Set it when the public port differs (nginx :443 in front of MinIO :9000) |
| `STATIC_STORAGE` | `local` (default, nginx serves `/static/` off disk) or `s3` (collectstatic uploads to the bucket) |
| `ALLOWED_HOSTS` | Comma-separated hostnames |
| `DJANGO_SERVERNAME` | Primary domain (nginx network alias) |
| `NGINX_EXPOSE_PORT` | Host port nginx listens on (default `80`) |
| `AUTH` | `jwt` or `cookie` — auth class switch |
| `COOKIE_SECURE` / `COOKIE_HTTPONLY` / `COOKIE_SAMESITE` | Cookie flags for cookie-based auth |
| `ACCESS_TOKEN_EXPIRE` / `REFRESH_TOKEN_EXPIRE` | JWT lifetimes (seconds) |
| `OBJECT_STORAGE` | `S3`, `MINIO`, or unset |

Full list: `deploy/env/.env.<env>.sample`.

### Renaming `MINIO_BUCKET_NAME`

MinIO is addressed path-style, so the bucket name is part of every media and
static URL. That makes it appear in nginx routing, in two places that update
differently:

| Where | Tracks `.env`? |
|---|---|
| `nginx/default.conf.template` — `location ~ /(${MINIO_BUCKET_NAME}\|…)/` | Yes, rendered by envsubst on container start |
| Host nginx (one of `deploy/nginx_host/conf.*.sample`, installed to `/etc/nginx/sites-available/`) | **No** — hand-edited |

`client_max_body_size` splits the same way: the container template renders
`NGINX_MAX_BODY_SIZE` from `.env`, and `config/settings.py` refuses to boot if
that value is below `DOCUMENT_MAX_FILE_SIZE`. The host tier is outside the repo,
so nothing checks it — set it at or above the container value by hand, or large
uploads die there with an HTML 413 before the API can answer.

The shipped host sample survives a rename because it proxies everything through
a catch-all `location /`. Add any path-specific `location` there and it must be
kept in step with the bucket name by hand.

Rename before first boot: the `mc` step in the compose files creates the bucket
and marks `publicuploads` anonymously readable only when it does not yet exist.
Renaming later leaves the old bucket and its objects in place.

### TLS and forwarded headers

The nginx container listens on plain `:80` and is normally fronted by a
host-level nginx terminating TLS via Certbot:

```
browser --https--> host nginx (deploy/nginx_host/) --http--> nginx container --http--> uWSGI
```

Because of that, set `USE_TRUSTED_PROXY=True` (so Django reads the forwarded
scheme) but keep `SECURE_SSL_REDIRECT=False` — the http→https redirect belongs
to the host nginx. Emit HSTS from one tier only.

---

## Resource Allocation (prod, `docker-compose.prod.yml` limits)

| Service | CPU | Memory |
|---------|-----|--------|
| web (uWSGI, 3 workers) | 2.0 | 1.5G |
| db (PostGIS) | 2.0 | 3G |
| redis | 0.5 | 512M |
| minio | 0.5 | 512M |
| worker (celery, concurrency 4) | 2.0 | 1.5G |
| beat | 0.5 | 256M |
| nginx | 0.5 | 256M |

Dev limits are lower — see `docker-compose.dev.yml`.

---

## uWSGI Settings

| Setting | Dev | Prod |
|---------|-----|------|
| workers | 1 | 3 |
| cheaper (min active) | — | 2 |
| harakiri timeout | 120s | 60s |
| max requests per worker | 1000 | 3000 |
| worker-reload-mercy | — | 360s |

## Celery Settings

| Setting | Dev | Prod |
|---------|-----|------|
| concurrency | 2 | 4 |
| max-memory-per-child | 300MB | 300MB |

Tasks must be idempotent — a worker recycling mid-task (memory limit or OOM) triggers a retry.

---

## Nginx

Config template: `nginx/default.conf.template` (repo root, mounted into the container — see `docker-compose.dev.yml` / `docker-compose.prod.yml`). `web` is internal-only (`expose: "8000"`); nginx is the only service published, via `NGINX_EXPOSE_PORT`.
For host-level reverse proxy / SSL (Certbot on host, not containerized): pick the
matching sample in `deploy/nginx_host/` — `conf.same-domain-devserver.sample`,
`conf.same-domain-dist.sample`, or `conf.split-domain.sample`.

```bash
sudo nginx -t
sudo systemctl reload nginx
```

---

## Logs

All services write to `./logs/` (mounted from host): `uwsgi.log` / `uwsgi.dev.log`, `worker.log`, `beat.log`.

## Backups

`deploy/backup/scripts/backup_db.sh` (copied to root as `scripts/backup-db.sh`) — pg_dump from the running `db` container, integrity-checked, retained per `RETENTION_DAYS`.
Config via `.env.backup` (see `deploy/env/.env.backup.sample`) or env vars. See `scripts/restore-db.sh`, `scripts/verify-backup.sh`, `scripts/backup-sync.sh`.

Edit `deploy/backup/scripts/backup_db.sh` (source of truth) then re-copy to `scripts/` — don't edit the two copies independently.
