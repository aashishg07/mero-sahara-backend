# Render (free) — temporary test deployment

A stop-gap until the Oracle VM is available (`deploy/oracle/`). It costs nothing,
but it is **for testing only**: see the limits at the end.

| Piece | Where | Free tier |
|---|---|---|
| Django API | Render web service (Docker, `render.yaml`) | 512 MB RAM, sleeps after ~15 min idle |
| Postgres + PostGIS | Neon | 0.5 GB, wakes in ~1 s |
| Dashboard | Cloudflare (unchanged) | — |

## 1. Create the database (Neon)

1. Sign up at <https://neon.tech> and create a project. Region: **AWS Asia Pacific (Singapore)**, Postgres 16 or 17.
2. In the SQL editor run: `CREATE EXTENSION IF NOT EXISTS postgis;`
3. From **Connect**, turn **Connection pooling off** and note the host, database, user and password.
   (Use the direct host, not the `-pooler` one: migrations need a direct connection.)

## 2. Create the backend (Render)

1. Sign up at <https://render.com> with GitHub and allow access to `mero-sahara-backend`.
2. **New → Blueprint**, choose the repo. Render reads `render.yaml`.
3. Fill in the prompted values: the four `POSTGRES_*` from Neon, and the Gmail
   address + app password for `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`.
4. Apply. The first Docker build takes ~5–10 minutes.
5. Push notifications: service → **Environment → Secret Files → Add**, name
   `firebase-service-account.json`, paste the contents of `secrets/firebase-service-account.json`.
   Without it, push falls back to logging.
6. Check `https://<service>.onrender.com/health/ready/`.

If Render gives the service a different URL than `mero-sahara-backend.onrender.com`,
update `BACKEND_URL` in the dashboard.

## 3. Create your admin account

Render's free tier has no shell, so run this once from your laptop against Neon:

```bash
docker compose run --rm --no-deps \
  -e POSTGRES_HOST=<neon-host> -e POSTGRES_DB=<db> -e POSTGRES_USER=<user> \
  -e POSTGRES_PASSWORD=<password> -e DB_SSLMODE=require \
  web python manage.py create_staff --email you@example.com --name "Your Name" \
      --role "Super Administrator" --superuser
```

## 4. Point the apps at it

- **Dashboard:** set `VITE_API_BASE=https://<service>.onrender.com` and redeploy.
- **Flutter app:** set the API base URL to `https://<service>.onrender.com`.
- Another dashboard origin? Add it to `CORS_ALLOWED_ORIGINS` in the Render dashboard.

## Limits (why this is not production)

- **Sleeps after ~15 min idle**; the next request takes 30–60 s. A free pinger
  (UptimeRobot / cron-job.org) hitting `/health/` every 10 min keeps it awake,
  but uses up the 750 free hours a month on its own.
- **Uploaded files are temporary**: the disk is wiped on every restart, sleep
  and deploy. For uploads that last, use Cloudflare R2: set `OBJECT_STORAGE=S3`,
  `AWS_S3_ENDPOINT_URL`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`,
  `AWS_STORAGE_BUCKET_NAME`, `AWS_REGION=auto`, and remove `SERVE_MEDIA`.
- **No Redis, no Celery worker**: `CELERY_TASK_ALWAYS_EAGER=True` runs emails,
  OTP, push and thumbnails inline (slower requests), and **scheduled (beat)
  tasks do not run**. The cache is in-process (`CACHE_BACKEND=locmem`), which
  is why uWSGI runs a single process.
- **OTP SMS** goes to the Render logs (`SMS_BACKEND=console`).

## Moving to Oracle later

Nothing here changes the Oracle setup: every switch above is off by default.
To keep the test data, dump Neon and restore it on the VM:

```bash
pg_dump "postgresql://<user>:<pw>@<neon-host>/<db>?sslmode=require" -Fc -f neon.dump
```
