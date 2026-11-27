# Cross-Origin Deployment (Separate Frontend and Backend Domains)

When the frontend (`https://app.example.com`) and backend (`https://api.example.com`)
are on different domains, five things break by default. Fix all five before
testing — they compound and the symptoms overlap.

---

## 1. Cookie SameSite — auth dead on arrival

**Default:** `COOKIE_SAMESITE=Strict`

Browser never sends a cookie on cross-site requests. Every authenticated API
call returns 401. Nothing works.

**Option A — Relax SameSite (cookie auth)**

```env
COOKIE_SAMESITE=None
COOKIE_SECURE=True    # mandatory when SameSite=None; requires HTTPS on both ends
```

`None` + `Secure` is the only browser-accepted combination for cross-origin
cookies. HTTP-only frontend or backend breaks this — both must be HTTPS.

**Option B — Switch to JWT (recommended for strict cross-domain)**

```env
AUTH=jwt
```

JWT sends the token in the `Authorization: Bearer <token>` header, which is
not subject to SameSite restrictions. No cookie, no SameSite problem.
See `docs/AUTHENTICATION.md` for the full JWT flow.

---

## 2. CORS — all API calls blocked

**Default:** `CORS_ALLOWED_ORIGINS` is set to a single origin in the sample.

Missing the frontend origin → browser blocks every preflight → no API call
reaches Django.

```env
CORS_ALLOWED_ORIGINS=https://app.example.com
```

Multiple frontends (e.g. staging + prod):

```env
CORS_ALLOWED_ORIGINS=https://app.example.com,https://staging.example.com
```

Do not use `CORS_ALLOW_ALL_ORIGINS=True` in production.

`CORS_ALLOWED_ORIGIN_REGEXES` is a second, regex-based allowlist for cases an
exact origin list cannot express — per-branch preview deploys, say. It is
**empty by default** and env-driven. It used to be hardcoded in
`config/settings.py` to two wildcard NAXA domains plus `localhost` on any port,
ungated by `DEBUG`, which meant every project forked from this boilerplate
granted those origins credentialed access to its production API.

Two rules when you do set it:

- **Anchor every pattern** with `^...$`. `example\.com` unanchored also matches
  `https://example.com.attacker.test`.
- **A wildcard subdomain is a standing risk.** `^https://.*\.example\.com$`
  trusts every current *and future* subdomain, including one lost to a dangling
  DNS record. Prefer exact origins in `CORS_ALLOWED_ORIGINS`.

`localhost` is appended automatically when `DEBUG=True`, and never otherwise —
in production it is an origin an attacker may be able to serve from against an
API that accepts credentials.

---

## 3. CSRF — write operations rejected

**Default:** `CSRF_TRUSTED_ORIGINS` is set to a single origin in the sample.

GET requests still work; POST / PUT / PATCH / DELETE return 403 if the frontend
origin is not trusted.

```env
CSRF_TRUSTED_ORIGINS=https://app.example.com
```

Note: with JWT auth (`AUTH=jwt`) and no cookie-based CSRF, this matters less —
but it is still required for Django admin and any session-backed view.

---

## 4. Email links point to the wrong domain

Password-reset, invitation, and verification emails embed frontend URLs built
from these env vars. If they default to the backend domain, the user lands on
the wrong server.

```env
FRONTEND_URL=https://app.example.com
LOGIN_URL=https://app.example.com/login/
RESET_PASSWORD_URL=https://app.example.com/reset-password
SET_PASSWORD_URL=https://app.example.com/set-password
```

These must always be the **frontend** domain, never the backend API domain.

---

## 5. MinIO presigned URL CORS

Private-file URLs look like `https://api.example.com/naxa/privateuploads/report.pdf`.
When the frontend on `https://app.example.com` fetches one, the browser sends a
cross-origin request to the backend domain. MinIO does not emit CORS headers by
default, so the browser blocks the response.

### Set a bucket CORS policy

Create a policy file (e.g. `cors.json`):

```json
[
  {
    "AllowedOrigins": ["https://app.example.com"],
    "AllowedMethods": ["GET"],
    "AllowedHeaders": ["*"],
    "ExposeHeaders": ["ETag"],
    "MaxAgeSeconds": 3600
  }
]
```

Apply via MinIO client:

```bash
mc alias set myminio http://localhost:9000 $MINIO_ROOT_USER $MINIO_ROOT_PASSWORD
mc anonymous set-json cors.json myminio/$MINIO_BUCKET_NAME
```

Or add to the `mc` init step in `docker-compose.prod.yml` so it applies on
first boot.

### Also confirm MINIO_PUBLIC_ENDPOINT is set

Presigned URLs must be signed against the origin the browser actually connects
to. In production this is almost always different from the internal endpoint.
See the `MINIO_PUBLIC_ENDPOINT` note in `deploy/env/.env.prod.sample` — if it
is not set, private-file URLs carry the wrong host and `SignatureDoesNotMatch`
errors result even before CORS is considered.

```env
MINIO_PUBLIC_ENDPOINT=https://api.example.com
```

---

## Checklist

| # | Setting | Cross-origin value |
|---|---------|-------------------|
| 1 | `COOKIE_SAMESITE` | `None` (+ `COOKIE_SECURE=True`) — or use `AUTH=jwt` |
| 2 | `CORS_ALLOWED_ORIGINS` | `https://app.example.com` |
| 3 | `CSRF_TRUSTED_ORIGINS` | `https://app.example.com` |
| 4 | `FRONTEND_URL`, `LOGIN_URL`, `RESET_PASSWORD_URL`, `SET_PASSWORD_URL` | All set to frontend domain |
| 5 | MinIO bucket CORS policy | Allow GET from frontend origin |
| 5 | `MINIO_PUBLIC_ENDPOINT` | Backend domain (`https://api.example.com`) |

All six rows must be addressed before cross-origin auth and file access work
correctly end-to-end.
