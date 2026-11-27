# Auth API — Mobile Developer Reference

> Sanity-checked endpoint list for handover. All paths relative to base URL.
> Swagger: `GET /api/docs/`

---

## Auth Mode

**Both transports are always active** — pick per client, no server config needed.
The `AUTH` env var selects nothing; it is validated at startup so a typo fails
loudly, but both authenticators are registered on every deployment (header
first). Mobile clients use **JWT (token)** mode.

| Mode | How tokens travel |
|------|-------------------|
| JWT | `Authorization: Bearer <access_token>` header |
| Cookie | Tokens in `httpOnly` cookies (browser-first) |

A request is accepted if it carries a valid JWT by *either* route, so a mobile
app and a browser SPA can hit the same instance.

Default token expiry: access = **15 min**, refresh = **7 days**.

---

## Endpoints

### Login — JWT

```
POST /api/v1/auth/token/login/
Auth required: No
Rate limited: Yes (auth_anon scope)
```

**Request**
```json
{
  "username": "john",
  "password": "SecurePass123!"
}
```
_or use `email` instead of `username`._

**Response 200**
```json
{
  "status": "success",
  "data": {
    "access": "<access_token>",
    "refresh": "<refresh_token>"
  }
}
```

**Errors**
| Code | Reason |
|------|--------|
| 401 | Wrong credentials (same message for wrong username OR wrong password — intentional) |
| 429 | Rate limit hit |

---

### Login — Cookie

```
POST /api/v1/auth/cookie/login/
Auth required: No
```

**Request**
```json
{
  "identifier": "john",
  "password": "SecurePass123!"
}
```
_`identifier` = username or email._

**Response 200** — tokens NOT in body; set as `httpOnly` cookies (`access_token`, `refresh_token`).
```json
{
  "status": "success",
  "data": { "user_id": 1, "username": "john", "email": "john@example.com" }
}
```

---

### Refresh Token — JWT

```
POST /api/v1/auth/token/refresh/
Auth required: No
```

**Request**
```json
{ "refresh": "<refresh_token>" }
```

**Response 200**
```json
{ "access": "<new_access_token>" }
```

**Errors**
| Code | Reason |
|------|--------|
| 401 | Refresh token expired or invalid — user must log in again |

---

### Refresh Token — Cookie

```
POST /api/v1/auth/cookie/refresh/
Auth required: No
```

No body required — reads refresh token from cookie automatically.

**Response 200** — new access token set in cookie.

---

### Logout

```
POST /api/v1/auth/logout/
Auth required: Yes
```

No body. Clears cookies and session server-side.

**Response 200**
```json
{ "status": "success", "message": "Successfully logged out." }
```

---

### Register

```
POST /api/v1/auth/register/
Auth required: No
```

**Request**
```json
{
  "username": "john",
  "email": "john@example.com",
  "password": "SecurePass123!",
  "first_name": "John",
  "last_name": "Doe"
}
```

**Response 201**
```json
{
  "status": "success",
  "message": "User created successfully",
  "data": { "user_id": 1, "username": "john", "email": "john@example.com" }
}
```

**Errors**
| Code | Reason |
|------|--------|
| 400 | Validation failure (weak password, missing field) |
| 409 | Username or email already exists |

> **Registering does not produce a usable account.** The user is created
> inactive and gets an email containing
> `/api/v1/auth/email-verification/<uidb64>/<token>/`. Until they open it,
> login returns **403** with an actionable message, not 401 — so the client
> should treat 403-on-login as "check your email to verify", distinct from
> 401 "wrong credentials". The link is single-use.

---

### Invite a User (admin)

```
POST /api/v1/users/invite/
Auth required: Yes — permission `user_can_create`
```

Admin-side account creation. Distinct from Register: **no password field**, because the invitee sets their own.

**Request**
```json
{
  "username": "john",
  "email": "john@example.com",
  "first_name": "John",
  "last_name": "Doe"
}
```

**Response 201**
```json
{
  "status": "success",
  "message": "Invitation sent successfully",
  "data": { "user_id": 36, "username": "john", "email": "john@example.com" }
}
```

**Errors**
| Code | Reason |
|------|--------|
| 400 | Validation failure (missing field, bad email) |
| 403 | Caller lacks `user_can_create` |
| 409 | Username or email already exists |

> The account is created inactive with **no usable password**, and the
> invitee is emailed a link to `SET_PASSWORD_URL/<uidb64>/<token>/`.
> Completing it goes through the ordinary **Reset Password** endpoint below,
> which sets the password *and* activates the account — one step, no separate
> email-verification click. A password is never emailed. If the link expires
> (`PASSWORD_RESET_EXPIRY_MINUTES`, default 15), the invitee uses Forgot
> Password for a fresh one.

---

### Get Current User

```
GET /api/v1/auth/me/
Auth required: Yes
```

**Response 200** — full user profile.

```json
{
  "status": "success",
  "data": {
    "user_id": 1,
    "username": "john",
    "email": "john@example.com",
    "is_superuser": false,
    "first_name": "John",
    "last_name": "Doe",
    "permissions": ["user_can_view", "dashboard_can_access"]
  }
}
```

`is_superuser` — when `true`, the client should grant full access without checking individual RBAC permissions. When `false`, check the `permissions` list per feature (e.g. `dashboard_can_access` to decide whether to show the dashboard route).

---

### Forgot Password

```
POST /api/v1/auth/forgot-password/
Auth required: No
```

**Request**
```json
{ "email": "john@example.com" }
```

**Response 200** — always succeeds even if email does not exist (prevents enumeration).
```json
{ "status": "success", "message": "Password reset email sent." }
```

---

### Reset Password (via email link)

```
POST /api/v1/auth/reset-password/<uidb64>/<token>/
Auth required: No
```

`uidb64` and `token` come from the reset link emailed to the user.

Also the completion step for an **admin invite** — the invite email points at
`SET_PASSWORD_URL` on the frontend, which submits here. When the account never
had a usable password (i.e. it was invited, not registered), a successful call
**also activates it**, so the invitee can sign in straight away. A reset on an
already-set-up account never changes `is_active` — forgot-password is not an
un-ban button.

**Request**
```json
{
  "new_password": "NewPass123!",
  "confirm_password": "NewPass123!"
}
```

**Response 200**
```json
{ "status": "success", "message": "Password has been reset successfully." }
```

**Errors**
| Code | Reason |
|------|--------|
| 400 | Passwords don't match, weak password, or token already used |
| 401 | Link expired (`PASSWORD_RESET_EXPIRY_MINUTES`, default 15) or invalid |

---

### Change Password

```
POST /api/v1/auth/change-password/
Auth required: Yes
```

**Request**
```json
{
  "old_password": "OldPass123!",
  "new_password": "NewPass456!",
  "confirm_password": "NewPass456!"
}
```

**Response 200**
```json
{ "status": "success", "message": "Password changed successfully." }
```

**Errors**
| Code | Reason |
|------|--------|
| 400 | Old password incorrect, passwords don't match, or weak new password |
| 401 | Not authenticated |

---

### Email Verification

```
GET /api/v1/auth/email-verification/<uidb64>/<token>/
Auth required: No
```

Called from the activation link in the registration email. Redirects to `LOGIN_URL` on success.

---

## Password Rules

- Minimum 8 characters
- At least 1 uppercase letter
- At least 1 lowercase letter
- At least 1 digit
- At least 1 special character

---

## Standard Response Envelope

All endpoints return:

```json
{
  "status": "success" | "error",
  "message": "Human-readable message",
  "data": { ... }
}
```

Error with field detail:
```json
{
  "status": "error",
  "message": "Validation failed",
  "errors": [{ "field": "email", "detail": "Invalid format" }]
}
```

---

## Superuser Access

Any Django user with `is_superuser = True` **bypasses all RBAC permission checks** automatically.
Use for admin/support accounts. Superuser status is set via Django admin or:

```bash
python manage.py createsuperuser
```

or via Django shell:
```python
User.objects.filter(username="admin").update(is_superuser=True, is_staff=True)
```

`GET /api/v1/auth/me/` always returns the `is_superuser` field. Recommended client-side flow:

```
if (user.is_superuser) {
    // full access — skip all permission checks
} else {
    // guard dashboard route
    if (!user.permissions.includes("dashboard_can_access")) redirect to /403
    // guard other features using their specific permission codes
}
```

`dashboard_can_access` is a frontend-only guard — the backend never checks it. It exists so non-superuser admins can be granted dashboard access via the normal role/permission assignment flow.

---

## JWT Flow (mobile)

```
1. POST /api/v1/auth/token/login/
   → store access_token (15 min) + refresh_token (7 days) securely

2. Every request:
   Authorization: Bearer <access_token>

3. On 401 → POST /api/v1/auth/token/refresh/
   body: { "refresh": "<refresh_token>" }
   → replace stored access_token

4. On refresh 401 → token expired → redirect to login
```

---

## Common HTTP Error Codes

| Code | Meaning |
|------|---------|
| 400 | Validation error — check `errors` array |
| 401 | Not authenticated or token expired |
| 403 | Authenticated but missing permission |
| 404 | Resource not found |
| 409 | Conflict — duplicate username/email |
| 429 | Rate limit exceeded |
| 500 | Server error — report to backend team |
