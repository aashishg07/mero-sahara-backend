# New Project Checklist (Backend)

Practical, do-this-in-order checklist for forking this boilerplate into a real project. `.claude/CLAUDE.md`'s "Adopting this boilerplate" section covers the mechanical fork steps (copy `.claude/`, rename the MinIO bucket, delete `geodata/`, rotate credentials) — this doc covers what's easy to forget once the fork is running: which env vars are actually required vs. silently-wrong-if-skipped, and the security-relevant switches added in the SiteInfo/superuser-IP/dashboard-split round of work.

Companion doc: `frontend-react-starter-kit-v1/docs/NEW_PROJECT_CHECKLIST.md` — several items below (permission seeding, `ALLOWED_SUPERUSER_IPS`, `allow_self_signup`) have a frontend-visible consequence and are cross-referenced there.

---

## 0. Global-only or scoped roles — decide this before anything else

There is no env var for this — it's a per-user, per-endpoint design (see
`.claude/rules/rbac.md`), but it still changes what *you* have to build:

**If this project will only ever need global roles** (most projects — one
admin role, one viewer role, no "org A can't see org B's data" requirement):
nothing to configure. `UserRole.scope_type` defaults to `"global"`, the scope
gate never runs, and you can delete `tenancy/` and its two
`RBAC_SCOPE_MODELS` entries in `config/settings.py` if you have no use for
organizations/projects at all (optional — leaving it unused is harmless).

**If this project needs organization/project-scoped roles** (multi-tenant,
"a manager only sees their own org's data"): you have real work to do beyond
seeding permissions —
1. Register your scope model(s) in `RBAC_SCOPE_MODELS` (`config/settings.py`).
2. Add `scope=`/`scope_from_url=` to the `@require_permission(...)` calls on
   every endpoint that should be scope-checked.
3. Denormalize every ancestor `_id` column a child model needs to be reachable
   from, derived from the parent at create time — never from client input.
4. Build list-endpoint filtering by hand — the scope gate authorizes acting on
   one named resource, it does **not** filter querysets. See
   `docs/USER_SCOPE.md` (required reading before step 1) and
   `tenancy/services/list_scope.py` for the reference implementation.

Read `.claude/rules/rbac.md` end to end before touching either path — it's
short and it's the source of truth the rest of this checklist assumes.

---

## 1. Env vars — three tiers, don't confuse them

### Tier 1 — hard-required (Django refuses to boot without these)

`config/settings.py::REQUIRED_ENV_VARS`:

| Var | Why it's here, not just "essential" |
|---|---|
| `SECRET_KEY` | Signs sessions AND every JWT. No safe default exists. |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | No DB, no app. |

Missing any of these → `ImproperlyConfigured` at import time, before a single request is served. This is the *only* tier that stops the container from starting — everything below is a silent-wrong-behavior risk, not a boot failure.

### Tier 2 — essential, no boot-time enforcement (get these wrong and something silently misbehaves)

| Var | Silent failure if skipped/wrong |
|---|---|
| `BACKEND_URL`, `FRONTEND_URL`, `LOGIN_URL`, `RESET_PASSWORD_URL`, `SET_PASSWORD_URL` | **No trailing slash.** Link builders append their own (`{base}/{uid}/{token}/`) — a trailing slash here produces a double slash, which the frontend router reads as a 404. This exact bug shipped once already this project (`local_docs/closed.md`); `settings.py` now `.rstrip("/")`s all of them, but the env value should still be entered without one for clarity. |
| `PROJECT_ENVIRONMENT` | Must be the literal string `production` in prod. Gates two things: the SMTP SSL-vs-TLS port choice, and — new this round — whether the Django-admin IP-allowlist middleware is even active (§3). Left at a dev-like value in prod, `/admin/` is reachable from anywhere regardless of `ALLOWED_SUPERUSER_IPS`. |
| `ALLOW_SELF_SIGNUP` | Unset = the DB flag (`siteinfo.SiteInfo.allow_self_signup`, editable at runtime) decides. If this project must **never** accept public registration, set it explicitly to `False` here — that's a hard override an admin UI toggle cannot undo. See §4. |
| `ALLOWED_SUPERUSER_IPS` | Empty/unset = no restriction on where a superuser session/token can be used from. Not enforced at boot, but this is the single highest-leverage security setting added this round — see §3, read it before setting it, it can lock you out. |
| Email creds (`EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`) | No code defaults at all. Unset in a real deployment → every transactional email (invite, password reset) silently fails to send, and the affected user just never gets their link. Local dev uses the console backend instead — don't mistake "works in dev" for "works in prod." |
| `APP_NAME` / `ORG_NAME` / `APP_LOGO_URL` / `PRIMARY_COLOR` / `BUTTON_COLOR` | **Read once**, at the very first `manage.py migrate`, to seed the SiteInfo singleton (§5) — not read again after. Get these wrong pre-migrate and you're editing them via `PATCH /api/v1/site-info/` afterward, not the env file. |
| `COOKIE_SECURE`, `COOKIE_SAMESITE` | Dev-sample ships `False`/`Lax` deliberately (plain-http local dev). **Must** be `True`/`Strict` (or `None` for a cross-site frontend — see `docs/CROSS_ORIGIN_DEPLOYMENT.md`) in production, or session cookies travel over plain HTTP. |
| `THROTTLE_AUTH` | Brute-force guard on login/register/reset. Don't loosen without a specific reason — it's `5/min` for a reason. |

### Tier 3 — genuinely optional / has a working default

Everything else in `deploy/env/.env.prod.sample` not listed above — throttle scopes beyond `THROTTLE_AUTH`, cache TTLs, token lifetimes, etc. Read the inline comment on each before changing it; the samples are the source of truth, not this doc.

---

## 2. First-boot sequence

```bash
cp deploy/env/.env.prod.sample .env   # or .env.dev.sample for local dev
# fill in every Tier 1 + Tier 2 var above; rotate every credential — nothing
# in the sample is a real secret

docker compose up -d
docker compose exec web python manage.py migrate       # seeds SiteInfo row 1 from APP_NAME etc.
docker compose exec web python manage.py seed_permissions   # expect 32 total
```

Verify immediately after:
- `GET /api/v1/site-info/` returns your actual `app_name`/`org_name`, not the sample's placeholder values or `"None"`.
- `manage.py seed_permissions` output shows 32 permissions, including `user_can_hard_delete` and `siteinfo_can_update` (new in the SiteInfo/superuser-IP round — see §6) and `task_can_view`/`task_can_create`/`task_can_delete` (added later, alongside the `tenancy.Task` model). If your local checkout shows a different count, something in this doc or the seed command has drifted; don't just assume 32 is still right, re-check `user/management/commands/seed_permissions.py`.

Then, per `.claude/CLAUDE.md`'s adoption steps (not repeated here): rotate credentials, rename `MINIO_BUCKET_NAME`, delete `geodata/` if not geospatial, replace `showcase/` + `/api/v1/sample/`.

### Two things the adoption steps don't call out

**Rename the OpenAPI schema.** `config/urls.py` builds `schema_view` with
`openapi.Info(title="My API", default_version="v1", description="API
documentation")`. That placeholder is what every generated client and every
`/api/docs/` visitor sees. Set the real project name and a description before
handing the schema to anyone.

**Decide what `showcase/` should still serve.** `HomeView` (`/`) and
`MarkdownDocView` (`/docs/<path>`) are unauthenticated and render this repo's
own `docs/*.md` — `ARCHITECTURE.md`, `PERMISSIONS.md`, `USER_SCOPE.md` — to
anybody who asks. That is the point for the boilerplate's own landing page and
an information leak on a real deployment: it publishes your authorization model
and your internal design notes. The path-traversal guard is sound (it resolves
against `BASE_DIR` and re-checks containment), so the risk is *what is
deliberately published*, not an escape. Pick one:

- delete `showcase/` and its four `config/urls.py` entries, or
- keep the landing page and drop the `markdown_doc` route, or
- gate both behind `settings.DEBUG`, the same way `/api/docs/` and `/silk/` are.

Note the landing page also links `/api/docs/` and `/silk/`, both of which are
DEBUG-only, so those links are dead in production regardless.

---

## 3. Superuser IP allowlist (`ALLOWED_SUPERUSER_IPS`) — read before setting

What it does: restricts where an `is_superuser` account can be used from — not RBAC roles, not ordinary users, only `is_superuser`. Enforced at four points: both JWT authentication classes (every authenticated request), both login endpoints, both refresh endpoints, and — production only (`PROJECT_ENVIRONMENT=production`) — the Django-admin path, which 404s for a disallowed IP instead of showing a login form.

What it does NOT do: restrict RBAC-permissioned non-superuser accounts (a "system admin" role can hold `user_can_delete`, `role_can_assign`, etc. and use them from anywhere — that's by design, see `local_docs/plan_v3.md`'s audience-model section). This is specifically a developer-tier control.

**Before setting it in production:**
1. Leave it empty and deploy everything else first.
2. Confirm your actual egress IP against real traffic (check server logs for the IP superuser requests arrive from) — don't guess.
3. Prefer a VPN exit IP over a raw office ISP IP if you have one (`devops/sumit.ovpn`-style setup) — more stable, and it follows staff off-site.
4. Only then set `ALLOWED_SUPERUSER_IPS` and redeploy.

**If you lock yourself out:** every superuser is now rejected over HTTP, including from the screen that would fix it. Recovery is server-side only — SSH in and either clear the env var or fix the CIDR, then restart the app. There is no in-app escape hatch by design (an in-app one would itself be a bypass).

---

## 4. Self-signup — two independent switches

- `siteinfo.SiteInfo.allow_self_signup` — DB-backed, runtime-editable via `PATCH /api/v1/site-info/`, no redeploy.
- `ALLOW_SELF_SIGNUP` env — deployment-level hard-off override. If explicitly `False`, no API call can re-enable signup; if unset, the DB flag alone decides.

Either way disabled → `POST /api/v1/auth/register/` returns a plain `404`, not a `403` — indistinguishable from a route that was never wired up, so it can't be probed/enumerated.

Decide deliberately per project: does this deployment ever want public self-registration? If never, set the env override; if it's a per-tenant/admin-configurable choice, leave the env unset and manage it via the API/UI toggle.

---

## 5. SiteInfo — branding + extensibility is now DB-backed, not env-backed

`siteinfo.SiteInfo` is a DB singleton (always `pk=1`), seeded once from the Tier 2 branding env vars at the first `migrate`, editable afterward only through the API:

- `GET /api/v1/site-info/` — public, unauthenticated. Returns `app_name`, `org_name`, `app_logo_url`, `primary_color`, `button_color`, `allow_self_signup`, plus `extra` (a free-form JSON object for project-specific scalar settings — no migration needed to add a new key) and `assets` (a dict of `{key: url}` for anything binary, e.g. a favicon).
- `PATCH /api/v1/site-info/` — requires `siteinfo_can_update` (RBAC, grantable to a project's admin role — not superuser-only).
- `POST /api/v1/site-info/logo/` and `POST /api/v1/site-info/assets/` — multipart uploads, same permission. Both resize via the shared `common.utils.image_service.ImageService` (also used by profile photos and, as of this round, document-file thumbnails) and preserve transparency (PNG output) instead of flattening to JPEG.

If a project needs a new siteinfo field later: a scalar goes in `extra` (zero migration), anything binary gets a new `SiteInfoAsset` row by key (zero core-model migration). Don't add new columns to `SiteInfo` itself for project-specific needs — that reintroduces the "every future field is a boilerplate-wide migration" problem this was built to close.

---

## 6. Permissions changed this round — check role assignments

`seed_permissions` seeds 32 permissions today. A few are recent additions and
start **unassigned to any role**:

- `user_can_hard_delete` — permanent, irreversible user deletion. Previously hardcoded to `is_superuser` only; now a grantable RBAC permission. A superuser still has it automatically (RBAC checks always short-circuit true for superusers) — but if you want a non-superuser "system admin" role to have this too, it must be explicitly granted. It is not granted to anything by default.
- `siteinfo_can_update` — branding/signup-toggle editing (§5). Also unassigned by default.
- `task_can_view` / `task_can_create` / `task_can_delete` — gate the `tenancy.Task` model (a leaf below Project, added to demonstrate ancestor-column reachability; see `.claude/rules/rbac.md`). Irrelevant if you delete `tenancy/` per §0's global-only path. Also unassigned by default.

`dashboard_can_access` is still seeded but no longer consulted by any route or view — the frontend's `/admin-dashboard` is superuser-only now, full stop (see the frontend checklist). Left in place rather than removed via a destructive migration; harmless to leave, safe to ignore.

**Action for every new project**: decide which roles (if any) should hold `user_can_hard_delete`, `siteinfo_can_update`, and the `task_can_*` set, and grant them explicitly — don't assume seeding a permission also assigns it anywhere.

---

## 7. Verification before calling a deployment done

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
pytest -v
ruff check . && ruff format --check .
python manage.py seed_permissions   # confirm the count you expect
```

Manually, against the real deployment:
- `GET /api/v1/site-info/` renders correct branding, not placeholder/`None` values.
- A forged/garbage activation or reset link is rejected (see `docs/AUTHENTICATION.md`).
- If `ALLOWED_SUPERUSER_IPS` is set: superuser login works from the allowed network, fails from an arbitrary one, and `/admin/` 404s from a disallowed IP in production.
- If self-signup is meant to be off: `POST /api/v1/auth/register/` returns 404.
- `/api/docs/` shows the project's own title, not `"My API"` (see §2).
- `/` and `/docs/ARCHITECTURE.md` return what you intended — either your
  landing page, or 404 if you removed `showcase/` (see §2).
- A non-numeric id 404s rather than 500ing: `GET /api/v1/users/abc/`.

## Related docs

`docs/AUTHENTICATION.md`, `docs/PERMISSIONS.md`, `docs/API_REFERENCE.md`, `docs/USER_SCOPE.md` (required reading before §0's scoped path), `.claude/rules/rbac.md`, `docs/CROSS_ORIGIN_DEPLOYMENT.md`, `local_docs/plan_v3.md` (the design record this checklist distills — read it for the *why*, not just the *what*).
