# API Reference

Complete API documentation with request/response examples and usage patterns.

---

## Table of Contents

- [Base URLs](#base-urls)
- [Authentication](#authentication)
- [Authentication Endpoints](#authentication-endpoints)
- [User Management Endpoints](#user-management-endpoints)
- [Permission Management Endpoints](#permission-management-endpoints)
- [Role Management Endpoints](#role-management-endpoints)
- [User Role (Scoped) Endpoints](#user-role-scoped-endpoints)
- [Tenancy Endpoints (Organization / Project / Task)](#tenancy-endpoints-organization--project--task)
- [Remaining Modules](#remaining-modules) — documents/files, site-info, activity-logs, geodata
- [Error Handling](#error-handling)
- [Testing](#testing)

---

> **Coverage note.** Every routed endpoint is listed. The auth, user,
> permission, role, user-role and tenancy sections carry full request/response
> examples; `documents`/`files`, `site-info`, `activity-logs` and `geodata` are
> covered as endpoint tables under
> [Remaining modules](#remaining-modules), since they take no unusual payloads.
> `/api/docs/` (DEBUG-only) has the generated schema. The URL conventions,
> pagination envelope, lookup contract and error shapes below apply to all of
> them uniformly.

## Base URLs

### Development
```
API Base: http://localhost:8000/api/v1/
Auth: http://localhost:8000/api/v1/auth/
Users: http://localhost:8000/api/v1/users/
Permissions: http://localhost:8000/api/v1/permissions/
Roles: http://localhost:8000/api/v1/roles/
User Roles: http://localhost:8000/api/v1/user-roles/
Docs: http://localhost:8000/api/docs/
```

### Production
```
API Base: https://yourdomain.com/api/v1/
Auth: https://yourdomain.com/api/v1/auth/
Users: https://yourdomain.com/api/v1/users/
Permissions: https://yourdomain.com/api/v1/permissions/
Roles: https://yourdomain.com/api/v1/roles/
User Roles: https://yourdomain.com/api/v1/user-roles/
```

---

## Authentication

This API supports two authentication methods:

### 1. Token-Based Authentication (Recommended for SPAs/Mobile)

Tokens are returned in the response body and sent via Authorization header.

**Login:**
```bash
POST /api/v1/auth/token/login/
```

**Usage:**
```bash
Authorization: Bearer <access_token>
```

### 2. Cookie-Based Authentication (Recommended for Web Apps)

Tokens are stored in HttpOnly cookies and automatically sent with requests.

**Login:**
```bash
POST /api/v1/auth/cookie/login/
```

**Usage:**
Cookies are automatically included in requests by the browser.

### Both transports are always active

`config/settings.py`'s `DEFAULT_AUTHENTICATION_CLASSES` registers
`CookieJWTAuthentication` and `CustomJWTAuthentication` together — DRF tries
each in order until one succeeds, so a request is accepted via **either** a
valid `Authorization` header **or** a valid access-token cookie against the
same running instance. Login/refresh under `token/*` and `cookie/*` both work
regardless of the `AUTH` env var, which is kept only for its own startup
validation (`jwt`/`cookie`) and is not otherwise consulted.

---

## Authentication Endpoints

### 1. Register User

Create a new user account.

**Endpoint:** `POST /api/v1/auth/register/`

**Authentication:** Not required

> **The new account is inactive until the emailed link is clicked.**
> Registration returns `is_active: false` and sends an activation email
> containing `/api/v1/auth/email-verification/<uidb64>/<token>/`. Logging in
> before that returns **403** (`UserInactiveException`), not 401. The link is
> single-use — activating changes the hash the token is derived from.
>
> Two operational consequences:
> - With `SEND_EMAILS=False` no email is sent, so nothing can self-activate.
>   Use `python manage.py activation_token <email> --activate` (or
>   `--reset` for a password-reset link) in dev/test environments.
> - The admin "create user" flow in the frontend posts to this same public
>   endpoint, so admin-created users are also inactive and receive an
>   activation email. That is deliberate — there is no separate privileged
>   create path.

**Request Body:**
```json
{
  "username": "johndoe",
  "email": "john@example.com",
  "password": "SecurePass123!",
  "first_name": "John",
  "last_name": "Doe"
}
```

**Success Response (201 Created):**
```json
{
  "id": 1,
  "username": "johndoe",
  "email": "john@example.com",
  "first_name": "John",
  "last_name": "Doe",
  "is_active": false,
  "date_joined": "2026-03-06T10:30:00Z"
}
```

**Error Responses:**
```json
// 400 - Validation Error
{
  "username": ["This field is required."],
  "email": ["Enter a valid email address."],
  "password": ["This field is required."]
}

// 400 - Username already exists
{
  "username": ["A user with that username already exists."]
}

// 400 - Weak password
{
  "message": "Password does not meet strength requirements",
  "code": 400
}
```

**Example:**
```bash
curl -X POST http://localhost:8000/api/v1/auth/register/ \
  -H "Content-Type: application/json" \
  -d '{
    "username": "johndoe",
    "email": "john@example.com",
    "password": "SecurePass123!",
    "first_name": "John",
    "last_name": "Doe"
  }'
```

---

### 2. Login (Token-Based)

Obtain JWT access and refresh tokens.

**Endpoint:** `POST /api/v1/auth/token/login/`

**Authentication:** Not required

**Request Body:**
```json
{
  "username": "johndoe",
  "password": "SecurePass123!"
}
```

**Success Response (200 OK):**
```json
{
  "access": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "refresh": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "user": {
    "id": 1,
    "username": "johndoe",
    "email": "john@example.com",
    "first_name": "John",
    "last_name": "Doe"
  }
}
```

**Error Responses:**
```json
// 401 - Invalid credentials
{
  "message": "Invalid email or password",
  "code": 401
}

// 403 - Account inactive
{
  "message": "User account is inactive",
  "code": 403
}
```

**Example:**
```bash
# Login and save tokens
curl -X POST http://localhost:8000/api/v1/auth/token/login/ \
  -H "Content-Type: application/json" \
  -d '{"username": "johndoe", "password": "SecurePass123!"}' \
  > tokens.json

# Extract access token
ACCESS_TOKEN=$(jq -r '.access' tokens.json)

# Use token in authenticated requests
curl -H "Authorization: Bearer $ACCESS_TOKEN" \
  http://localhost:8000/api/v1/users/1/
```

---

### 3. Login (Cookie-Based)

Login with tokens stored in HttpOnly cookies.

**Endpoint:** `POST /api/v1/auth/cookie/login/`

**Authentication:** Not required

**Request Body:**
```json
{
  "identifier": "johndoe",
  "password": "SecurePass123!"
}
```

**Success Response (200 OK):**
```json
{
  "id": 1,
  "username": "johndoe",
  "email": "john@example.com",
  "first_name": "John",
  "last_name": "Doe"
}
```

**Set-Cookie Headers:**
```
Set-Cookie: access_token=eyJhbGci...; HttpOnly; Secure; SameSite=Strict
Set-Cookie: refresh_token=eyJhbGci...; HttpOnly; Secure; SameSite=Strict
```

**Example:**
```bash
# Login and save cookies
curl -X POST http://localhost:8000/api/v1/auth/cookie/login/ \
  -H "Content-Type: application/json" \
  -d '{"identifier": "johndoe", "password": "SecurePass123!"}' \
  -c cookies.txt

# Use cookies in subsequent requests
curl -b cookies.txt \
  http://localhost:8000/api/v1/users/1/
```

---

### 4. Refresh Token (Token-Based)

Obtain a new access token using a refresh token.

**Endpoint:** `POST /api/v1/auth/token/refresh/`

**Authentication:** Not required (uses refresh token)

**Request Body:**
```json
{
  "refresh": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."
}
```

**Success Response (200 OK):**
```json
{
  "access": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."
}
```

**Error Response:**
```json
// 401 - Invalid or expired refresh token
{
  "message": "Refresh token is invalid or has expired",
  "code": 401
}
```

**Example:**
```bash
curl -X POST http://localhost:8000/api/v1/auth/token/refresh/ \
  -H "Content-Type: application/json" \
  -d '{"refresh": "your_refresh_token_here"}'
```

---

### 5. Refresh Token (Cookie-Based)

Refresh access token using cookie.

**Endpoint:** `POST /api/v1/auth/cookie/refresh/`

**Authentication:** Requires refresh_token cookie

**Success Response (200 OK):**
```json
{
  "message": "Access token refreshed"
}
```

**Set-Cookie Header:**
```
Set-Cookie: access_token=eyJhbGci...; HttpOnly; Secure; SameSite=Strict
```

**Example:**
```bash
curl -X POST http://localhost:8000/api/v1/auth/cookie/refresh/ \
  -b cookies.txt -c cookies.txt
```

---

### 6. Forgot Password

Request a password reset email.

**Endpoint:** `POST /api/v1/auth/forgot-password/`

**Authentication:** Not required

**Request Body:**
```json
{
  "email": "john@example.com"
}
```

**Success Response (200 OK):**
```json
{
  "message": "If this email is registered, you will receive an email shortly."
}
```

**Security Note:**
Always returns success to prevent email enumeration attacks. If the email exists, a reset link is sent. If not, no action is taken.

**Example:**
```bash
curl -X POST http://localhost:8000/api/v1/auth/forgot-password/ \
  -H "Content-Type: application/json" \
  -d '{"email": "john@example.com"}'
```

**Development Mode:**
When `DEBUG=True`, the reset link is printed to console logs instead of being emailed.

---

### 7. Reset Password

Reset password using the token from email.

**Endpoint:** `POST /api/v1/auth/reset-password/<uidb64>/<token>/`

**Authentication:** Not required (uses token from email)

**URL Parameters:**
- `uidb64`: Base64-encoded user ID (from email link)
- `token`: Reset token (from email link)

**Request Body:**
```json
{
  "new_password": "NewSecurePass123!",
  "confirm_password": "NewSecurePass123!"
}
```

**Success Response (200 OK):**
```json
{
  "message": "Password has been reset successfully."
}
```

**Error Responses:**
```json
// 400 - Invalid token
{
  "message": "Password reset link is invalid",
  "code": 400
}

// 400 - Expired token
{
  "message": "Password reset link has expired",
  "code": 400
}

// 400 - Password mismatch
{
  "message": "Passwords do not match",
  "code": 400
}

// 400 - Weak password
{
  "message": "Password does not meet strength requirements",
  "code": 400
}
```

**Example:**
```bash
curl -X POST http://localhost:8000/api/v1/auth/reset-password/MQ/abc123-xyz/ \
  -H "Content-Type: application/json" \
  -d '{
    "new_password": "NewSecurePass123!",
    "confirm_password": "NewSecurePass123!"
  }'
```

---

### 8. Change Password

Change password for authenticated user.

**Endpoint:** `POST /api/v1/auth/change-password/`

**Authentication:** Required

**Request Body:**
```json
{
  "old_password": "SecurePass123!",
  "new_password": "NewSecurePass123!",
  "confirm_password": "NewSecurePass123!"
}
```

**Success Response (200 OK):**
```json
{
  "message": "Password changed successfully."
}
```

**Error Responses:**
```json
// 401 - Wrong old password
{
  "message": "Current password is incorrect",
  "code": 401
}

// 400 - Password mismatch
{
  "message": "Passwords do not match",
  "code": 400
}

// 400 - Weak password
{
  "message": "Password does not meet strength requirements",
  "code": 400
}
```

**Example:**
```bash
curl -X POST http://localhost:8000/api/v1/auth/change-password/ \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{
    "old_password": "SecurePass123!",
    "new_password": "NewSecurePass123!",
    "confirm_password": "NewSecurePass123!"
  }'
```

---

### 9. Logout

Logout the authenticated user.

**Endpoint:** `POST /api/v1/auth/logout/`

**Authentication:** Required

**Success Response (200 OK):**
```json
{
  "message": "Successfully logged out."
}
```

**Note:** For JWT authentication, logout is stateless. The client should discard tokens. For cookie-based authentication, cookies are cleared.

**Example:**
```bash
curl -X POST http://localhost:8000/api/v1/auth/logout/ \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

---

### 10. Email Verification

Verify user email address (called from email link).

**Endpoint:** `GET /api/v1/auth/email-verification/<uidb64>/<token>/`

**Authentication:** Not required

**URL Parameters:**
- `uidb64`: Base64-encoded user ID
- `token`: Activation token

**Success Response:**
Redirects to login page with success message.

**Error Response:**
Returns HTML with "Activation link is invalid!" message.

---

## User Management Endpoints

> Every `<id>` below is the Django **User** pk, exposed on list rows as
> `user_id` — not the separate `UserProfile` row id that the detail response
> also happens to return as `id`. Passing the wrong one 404s.

### 1. Invite a User (admin)

Create an account **without choosing a password**. The invitee sets their own through an emailed single-use link, which also activates the account.

Use this instead of `POST /auth/register/` for admin-created users — register is the public self-signup path and requires a password the new user would never receive.

**Endpoint:** `POST /api/v1/users/invite/`

**Authentication:** Required. Needs **`user_can_create`**.

**Body:**
```json
{
  "username": "newuser1",
  "email": "newuser@example.com",
  "first_name": "New",
  "last_name": "User"
}
```

There is no `password` field; sending one is ignored.

**Success Response (201 Created)** — the profile itself, with `message`
merged in as a sibling key. There is no `{status, data}` envelope:
```json
{
  "user_id": 36,
  "username": "newuser1",
  "email": "newuser@example.com",
  "...": "full profile",
  "message": "Invitation sent successfully"
}
```

The created account has `is_active=false` and no usable password until the invite is completed.

**Error Responses:**
```json
// 403 - missing user_can_create
{ "message": "Permission denied", "code": 403 }

// 409 - username or email already taken
{ "message": "Email already exists", "code": 409 }
```

**Example:**
```bash
curl -X POST http://localhost:8000/api/v1/users/invite/ \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"username":"newuser1","email":"newuser@example.com","first_name":"New","last_name":"User"}'
```

**Completing the invite:** the emailed link points at `SET_PASSWORD_URL/<uidb64>/<token>/` on the frontend, which submits to the ordinary reset endpoint — `POST /api/v1/auth/reset-password/<uidb64>/<token>/` (Authentication Endpoints §7). That call sets the password *and* activates the account, because the account had no usable password. Ordinary resets on an already-set-up account never activate it.

If the link expires (`PASSWORD_RESET_EXPIRY_MINUTES`, default 15), the invitee uses **Forgot password** to get a fresh one.

---

### 2. List Users

Paginated user list for table/admin views. Search uses PostgreSQL trigram
similarity on username/email/first_name (falls back to `icontains` for
queries under 3 characters); a purely numeric `search` matches by user id
exactly.

**Endpoint:** `GET /api/v1/users/`

**Authentication:** Required (`user_can_view`)

**Query Parameters:**
- `search` (optional): username/email/first_name substring, or a numeric user id
- `page` (optional, default 1)
- `page_size` (optional, default 10, max 100)

**Success Response (200 OK):**
```json
{
  "links": { "next": null, "previous": null },
  "total_pages": 1,
  "count": 2,
  "current_page": 1,
  "page_size": 10,
  "results": [
    {
      "user_id": 1,
      "email": "john@example.com",
      "username": "johndoe",
      "first_name": "John",
      "last_name": "Doe",
      "phone": null,
      "gender": "Male",
      "thumbnail": null,
      "role_count": 2
    }
  ]
}
```

Note: this is intentionally a narrower row shape than the detail endpoint
below (no `id`, no `image`, no `is_superuser`) — it's what the admin table
needs, not the full profile.

**Example:**
```bash
curl -H "Authorization: Bearer $ACCESS_TOKEN" \
  "http://localhost:8000/api/v1/users/?search=john&page=1&page_size=10"
```

---

### 3. Get Single User

Retrieve full profile details for a specific user by id.

**Endpoint:** `GET /api/v1/users/<int:pk>/`

**Authentication:** Required (`user_can_view`)

**Success Response (200 OK)** — `UserProfileSerializer` fields, plus the
`role`/`scope` descriptors the view merges in so an admin form can pre-select
the current assignment (both `null` when the user holds no role). Note
`is_superuser` is **not** here: this endpoint only requires `user_can_view`,
and the flag stays on `/users/me/` so a viewer cannot enumerate superusers.
```json
{
  "user_id": 1,
  "username": "johndoe",
  "email": "john@example.com",
  "id": 1,
  "first_name": "John",
  "last_name": "Doe",
  "first_name_ne": null,
  "last_name_ne": null,
  "middle_name": null,
  "middle_name_ne": null,
  "gender": "Male",
  "phone": null,
  "office_number": null,
  "address": null,
  "image": null,
  "thumbnail": null,
  "role": { "id": 4, "name": "acme_admin" },
  "scope": { "scope_type": "organization", "scope_id": 3 }
}
```

**Example:**
```bash
curl -H "Authorization: Bearer $ACCESS_TOKEN" \
  http://localhost:8000/api/v1/users/1/
```

---

### 4. Update Own Profile

Update the *authenticated* user's own profile — never takes an id, always
targets `request.user`.

**Endpoint:** `PATCH` or `PUT /api/v1/users/me/`

**Authentication:** Required (self only, no permission needed)

**Body (all optional, `multipart/form-data` if uploading `image`):**
`first_name`, `last_name`, `first_name_ne`, `last_name_ne`, `middle_name`,
`middle_name_ne`, `gender`, `phone`, `office_number`, `address`, `image`

**Success Response (200 OK):** same shape as Get Single User, plus `"message": "Profile updated successfully"`.

**Example:**
```bash
curl -X PATCH http://localhost:8000/api/v1/users/me/ \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -F "phone=9812345678"
```

---

### 5. Update Another User's Profile By Id

Admin/owner path — the only way to edit a profile that isn't the caller's own.

**Endpoint:** `PATCH` or `PUT /api/v1/users/<int:pk>/`

**Authentication:** Required. Allowed if the caller is the **owner** (`pk == request.user.id`), a **superuser**, or holds **`user_can_update`** — otherwise 403.

**Body:** same fields as Update Own Profile above.

**Success Response (200 OK):** same shape as Get Single User, plus `"message": "User updated successfully"`.

**Error Response:**
```json
// 403 - not owner, not superuser, no user_can_update
{ "message": "You do not have permission to update this user's profile.", "code": 403 }
```

**Example:**
```bash
curl -X PATCH http://localhost:8000/api/v1/users/5/ \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -F "first_name=Updated"
```

---

### 6. Soft Delete User

Mark user as deleted (reversible) — sets `is_deleted=True`, `is_active=False`.

**Endpoint:** `DELETE /api/v1/users/<int:pk>/`

**Authentication:** Required (`user_can_delete`)

**Success Response:** `204 No Content`

**Example:**
```bash
curl -X DELETE http://localhost:8000/api/v1/users/1/ \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

---

### 7. Restore User

Restore a soft-deleted user.

**Endpoint:** `POST /api/v1/users/<int:pk>/restore/`

**Authentication:** Required (`user_can_restore`)

**Success Response (200 OK):** Get Single User shape, plus `"message": "User restored successfully"`.

**Example:**
```bash
curl -X POST http://localhost:8000/api/v1/users/1/restore/ \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

---

### 8. List Deleted Users

**Endpoint:** `GET /api/v1/users/deleted/`

**Authentication:** Required (`user_can_view_deleted`)

**Query Parameters:** same `search`/`page`/`page_size` as List Users.

**Success Response (200 OK):** same paginated envelope as List Users, but over soft-deleted `UserProfile` rows (full model fields, image/thumbnail resolved to URLs).

**Example:**
```bash
curl -H "Authorization: Bearer $ACCESS_TOKEN" \
  http://localhost:8000/api/v1/users/deleted/
```

---

### 9. Hard Delete User (Superuser Only)

Permanently delete a user from the database. **Irreversible** — deletes the `UserProfile` and the Django `User` row (cascades to related data).

**Endpoint:** `DELETE /api/v1/users/<int:pk>/hard-delete/`

**Authentication:** Required, superuser only (checked directly, not via `user_can_*` permission — no non-superuser role can ever be granted this).

**Success Response:** `204 No Content` — empty body.

Previously `200` with a `{"message": ...}` warning. Every DELETE in this API now
answers 204; see [DELETE responses](#delete-responses).

**Error Response:**
```json
// 403 - not superuser
{ "message": "Superuser access required", "code": 403 }
```

**Example:**
```bash
curl -X DELETE http://localhost:8000/api/v1/users/5/hard-delete/ \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

---

## Permission Management Endpoints

> Full contract (every field, every error case): [`PERMISSIONS.md`](PERMISSIONS.md).
> `.claude/rules/rbac.md` is the source of truth these examples are generated from.

Permission rows are `{id, code, description}`. Create/update/delete are
**superuser only** (`@require_superuser`) — there is no grantable
`permission_can_create`/`_update`/`_delete` codename. Every permission code is
hardcoded into a `@require_permission(...)` call in source, so minting one at
runtime gates nothing.

| # | Action | Endpoint | Auth |
|---|--------|----------|------|
| 1 | Create | `POST /api/v1/permissions/` | superuser only |
| 2 | List | `GET /api/v1/permissions/` | `permission_can_view` |
| 3 | Detail | `GET /api/v1/permissions/<int:pk>/` | `permission_can_view` |
| 4 | Update (description) | `PATCH /api/v1/permissions/<int:pk>/` | superuser only |
| 5 | Delete | `DELETE /api/v1/permissions/<int:pk>/` | superuser only |

**Create/Update body:** `{"code": "user_can_delete", "description": "Can delete users"}` (update takes `description` only — code is immutable).

`PUT` is accepted as an alias for `PATCH` on the detail route. Prefer `PATCH`;
`PUT` used to be the only mapped verb and `PATCH` answered 405.

**Example:**
```bash
curl -H "Authorization: Bearer $ACCESS_TOKEN" \
  http://localhost:8000/api/v1/permissions/
```

---

## Role Management Endpoints

> Full contract: [`PERMISSIONS.md`](PERMISSIONS.md) and `.claude/rules/rbac.md`.

A role **is** a Django `Group`; permissions are attached to it separately via
`assign_permissions`, not at creation. All endpoints below identify a role by
integer `id`, never by name.

| # | Action | Endpoint | Auth |
|---|--------|----------|------|
| 1 | Create | `POST /api/v1/roles/` | `role_can_create` |
| 2 | List | `GET /api/v1/roles/` | `role_can_view` |
| 3 | Detail | `GET /api/v1/roles/<int:pk>/` | `role_can_view` |
| 4 | Update (description) | `PATCH /api/v1/roles/<int:pk>/` | `role_can_update` |
| 5 | Assign permissions | `POST /api/v1/roles/<int:pk>/permissions/` | `role_can_update` |
| 6 | Delete | `DELETE /api/v1/roles/<int:pk>/` | `role_can_delete` |
| 7 | Assign to user (global or scoped) | `POST /api/v1/roles/assign-user/` | `role_can_assign` |
| 8 | Remove from user | `POST /api/v1/roles/remove-user/` | `role_can_remove` |

**Create body:** `{"name": "Manager", "description": "..."}`
**Assign-permissions body:** `{"permission_codes": ["user_can_view", "user_can_update"]}`
**Assign/remove-to-user body** (role_id-based, **not** role name):
```json
{"user_id": 123, "role_id": 5, "scope_type": "organization", "scope_id": 4}
```
`scope_type` defaults to `"global"`; `scope_id` is required unless
`scope_type` is `"global"`. Assigning a different role **replaces** the
user's previous assignment (one role per user) and syncs `user.groups` in the
same transaction.

**Example:**
```bash
curl -X POST http://localhost:8000/api/v1/roles/assign-user/ \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"user_id": 123, "role_id": 5}'
```

---

## User Role (Scoped) Endpoints

Registered scope types come from `settings.RBAC_SCOPE_MODELS` — by default
`organization` and `project` (plus the always-available `global`). There is
no `campaign` scope in this boilerplate; add one only if your project
registers it.

| # | Action | Endpoint | Auth |
|---|--------|----------|------|
| 1 | Assign role at scope | `POST /api/v1/user-roles/assign/` | `role_can_assign` |
| 2 | Remove role at scope | `POST /api/v1/user-roles/remove/` | `role_can_remove` |
| 3 | Get user's role at a scope | `GET /api/v1/user-roles/<int:user_id>/in-scope/?scope_type=&scope_id=` | `role_can_view` |
| 4 | List users at a scope | `GET /api/v1/user-roles/scope-users/?scope_type=&scope_id=` | `role_can_view` |

Body for #1/#2: `{"user_id": 123, "role_id": 5, "scope_type": "project", "scope_id": 456}`
(`scope_type` optional, defaults `"global"`; `scope_id` required unless global).

`user-role-in-scope` is an **exact match**, not reachability — a role sitting
on the parent organization is not returned when querying one of its
projects (that's what the scope *gate* is for, not this lookup). Response
rows are `{id, user_id, role_id, scope_type, scope_id, created_at, updated_at}`.

**Example:**
```bash
curl -X POST http://localhost:8000/api/v1/user-roles/assign/ \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"user_id": 123, "role_id": 5, "scope_type": "project", "scope_id": 456}'
```

---

## Tenancy Endpoints (Organization / Project / Task)

Optional app (`tenancy/`) — delete it and its `RBAC_SCOPE_MODELS` entries if
the project has no need for organization/project scoping. Full contract:
[`RBAC_CLIENT_CONTRACT.md`](RBAC_CLIENT_CONTRACT.md) and `.claude/rules/rbac.md`.

`GET`/`POST /api/v1/organizations/` and `GET`/`POST /api/v1/projects/` are the
one shape the scope gate can't reach on its own (no resource id in a URL kwarg)
— they filter/validate explicitly against the caller's own role instead. Every
`{pk}` endpoint runs the scope gate.

Organization and Project both expose the full CRUD set:
`GET`/`POST /api/v1/{organizations,projects}/`,
`GET`/`PATCH`/`DELETE /api/v1/{organizations,projects}/{id}/`, plus
`GET /api/v1/{organizations,projects}/lookup/`. Organization additionally has
`GET /api/v1/organizations/{id}/roles/` and
`POST /api/v1/organizations/{id}/roles/{add,remove}/`.

**Task** — a leaf one level below Project, added to prove ancestor-column
reachability past one hop. Not itself a `RBAC_SCOPE_MODELS` key (nothing is
ever assigned a role scoped to a task):

| Action | Endpoint | Auth |
|---|---|---|
| List tasks under a project | `GET /api/v1/projects/<int:project_id>/tasks/` | `task_can_view`, scope=`project` |
| Create task under a project | `POST /api/v1/projects/<int:project_id>/tasks/` | `task_can_create`, scope=`project` |
| Get one task | `GET /api/v1/tasks/<int:pk>/` | `task_can_view` |
| Delete a task | `DELETE /api/v1/tasks/<int:pk>/` | `task_can_delete` |

`task_list`/`task_add` are nested under a real `project_id` path segment
(not a `?project_id=` query param) specifically so the scope gate's
`scope_from_url` can read it. `task_detail`/`task_delete` scope-check
manually against Task's denormalized `organization_id`/`project_id` columns,
since Task isn't a registered scope type.

---

<a id="remaining-modules"></a>
## Remaining Modules

Same conventions as everything above: `IsAuthenticated` unless stated, the
pagination envelope on every list, `{message, code}` on every error, **204 on
every DELETE**, and numeric-only detail ids.

### Documents (`/api/v1/documents/`)

| Action | Endpoint | Auth |
|---|---|---|
| List | `GET /api/v1/documents/` | `document_can_view` |
| Create | `POST /api/v1/documents/` | `document_can_create` |
| Detail | `GET /api/v1/documents/<int:pk>/` | `document_can_view` |
| Update | `PATCH /api/v1/documents/<int:pk>/` | `document_can_edit` |
| Delete (soft) | `DELETE /api/v1/documents/<int:pk>/` | `document_can_delete` |
| Attach a file | `POST /api/v1/documents/<int:pk>/files/` | `document_can_edit` |
| Detach a file | `DELETE /api/v1/documents/<int:pk>/files/<int:file_id>/` | `document_can_edit` |

**Create body:** `{"name": "Budget 2026", "title": "...", "description": "...", "document_type": "general"}`
— `name` is required and unique among non-deleted rows (409 on duplicate);
`document_type` is one of `general`/`report`/`image`/`archive`, default
`general`. **Attach body:** `{"file_id": 12}`.

`PATCH` is partial — omitted fields are left alone, not blanked. `PUT` is
accepted as an alias and behaves identically; it used to be the only mapped
verb, with `PATCH` answering 405.

### Files (`/api/v1/files/`)

| Action | Endpoint | Auth |
|---|---|---|
| List | `GET /api/v1/files/` | `document_can_view` |
| Upload | `POST /api/v1/files/` | `document_can_create` |
| Detail | `GET /api/v1/files/<int:pk>/` | `document_can_view` |
| Delete (soft) | `DELETE /api/v1/files/<int:pk>/` | `document_can_delete` |
| Download URL | `GET /api/v1/files/<int:pk>/download/` | `document_can_view` |

**Upload:** `multipart/form-data`, single field `file`. Responds **201** with the
file record. Uploading a byte-identical file returns 201 with the *existing*
record rather than storing a second copy — dedup is by SHA-256 of the content,
so treat 201 as "this file is registered", not "a new row was created".

Type is detected from the file's own bytes, not the `Content-Type` header:
PDF, DOC/DOCX, JPEG, PNG, GIF, plain text. Anything else is **400**.

Over `DOCUMENT_MAX_FILE_SIZE` (default 50 MB) is **413** — it was 400. Size is
checked before type, so an oversize file of a forbidden type reports the size.
A 413 whose body is HTML rather than `{message, code}` came from nginx, not from
this API: that means the deployment's `client_max_body_size` is set below the
application's cap somewhere in front of it (see `docs/SCALING.md` §7).

Image uploads elsewhere — `PATCH /api/v1/users/me/` (`image`),
`POST /api/v1/site-info/logo/`, `POST /api/v1/site-info/assets/` — are capped
separately by `MAX_IMAGE_UPLOAD_SIZE` (default 5 MB) and also answer **413**.

`download/` returns `{"download_url": "..."}` — a presigned, expiring URL for
S3/MinIO. Fetch it and follow it; do not cache it.

`GET /api/v1/files/` did not exist before and answered 405.

### Site info (`/api/v1/site-info/`)

A singleton — one row, so **no `{id}` segment**. This is the one resource not
behind a DRF router.

| Action | Endpoint | Auth |
|---|---|---|
| Read branding | `GET /api/v1/site-info/` | **AllowAny** |
| Update | `PATCH /api/v1/site-info/` | `siteinfo_can_update` |
| Replace logo | `POST /api/v1/site-info/logo/` | `siteinfo_can_update` |
| Upsert a named asset | `POST /api/v1/site-info/assets/` | `siteinfo_can_update` |

`GET` is public and is what a pre-login screen should call for the app name,
org name, logo URL, theme colours, the `allow_self_signup` flag (use it to show
or hide the register link) and the freeform `extra` object.

**PATCH body** — any subset of `app_name`, `org_name`, `primary_color`,
`button_color`, `allow_self_signup`, `extra`. The logo is **not** settable here.
**Logo/asset upload:** `multipart/form-data`; `logo/` takes `file`, `assets/`
takes `key` + `file` and replaces the asset at that key.

Image processing (EXIF strip, resize) runs asynchronously, so the URL returned
immediately after an upload may briefly point at the unprocessed original.

### Activity logs (`/api/v1/activity-logs/`)

Read-only — entries are written server-side on every mutation, never by a client.

| Action | Endpoint | Auth |
|---|---|---|
| List all | `GET /api/v1/activity-logs/` | `activity_log_can_view` |
| Own activity | `GET /api/v1/activity-logs/me/` | authenticated only |
| Detail | `GET /api/v1/activity-logs/<int:pk>/` | `activity_log_can_view` |

List query params: `search` (matches action / message / username), `action`
(exact), `user_id`, plus `page`/`page_size`. `me/` ignores `user_id` — it is
always the caller, so an ordinary user can see their own history without holding
`activity_log_can_view`.

Detail carries `before_data` and `current_data`, the serialized state either side
of the change.

### Geodata (`/api/v1/provinces/` … ) — optional app

**AllowAny**, read-only reference data. Delete the app on a non-geospatial
project.

| Resource | List | Detail | Lookup |
|---|---|---|---|
| Provinces | `GET /api/v1/provinces/` | `GET /api/v1/provinces/<int:pk>/` | `GET /api/v1/provinces/lookup/` |
| Districts | `GET /api/v1/districts/?province=<cbs>` | `GET /api/v1/districts/<cbs_code>/` | `GET /api/v1/districts/lookup/?province=<cbs>` |
| Municipalities | `GET /api/v1/municipalities/?district=<cbs>&province=<cbs>` | `GET /api/v1/municipalities/<cbs_code>/` | `GET /api/v1/municipalities/lookup/?district=<cbs>` |
| Wards | `GET /api/v1/wards/?municipality=<cbs>` | `GET /api/v1/wards/<int:pk>/` | `GET /api/v1/wards/lookup/?municipality=<cbs>` |

⚠️ **The detail id is not uniform.** Provinces and wards take a real primary
key; districts and municipalities take a **CBS code**. Both are numeric, so
nothing errors — you just get the wrong row if you pass the wrong one. Use the
`lookup/` endpoints to populate cascading selects and you will always hold the
right identifier.

Geometry, for map layers:
- `GET /api/v1/provinces/centroids/` — GeoJSON `FeatureCollection` of province centroids.
- `GET /api/v1/vector-tiles/{layer}/{z}/{x}/{y}/` — Mapbox Vector Tile bytes,
  `layer` ∈ `province`/`district`/`municipality`/`ward`. **204** for an empty
  tile. Optional integer filters: `province_id`, `district_id`,
  `municipality_id`, `ward_id`, `ward_number`, `limit`, `offset`. Any other
  query param is **400**. Errors come back as JSON `{message, code}` even though
  success is binary.

---

## Error Handling

### Error Response Format

All errors follow this format:

```json
{
  "message": "Error description",
  "code": 400
}
```

### HTTP Status Codes

| Code | Meaning | Description |
|------|---------|-------------|
| 200 | OK | Request successful |
| 201 | Created | Resource created successfully |
| 204 | No Content | **Every** successful DELETE. No body — see below |
| 400 | Bad Request | Invalid input or validation error |
| 401 | Unauthorized | Authentication required or invalid credentials |
| 403 | Forbidden | Authenticated but not authorized |
| 404 | Not Found | Resource not found, **or a malformed id** — see below |
| 409 | Conflict | Unique constraint violated (duplicate name/email) |
| 500 | Internal Server Error | Server error |

<a id="delete-responses"></a>
#### DELETE responses

Every DELETE endpoint answers **`204 No Content` with an empty body**. Do not
read a `message` off a delete response and do not test for `200`.

This was not always uniform: organizations, projects, tasks, roles, permissions,
`DELETE /users/me/image/` and `DELETE /users/{id}/hard-delete/` used to return
`200 {"message": "X deleted successfully"}` while users, documents and files
returned 204 — so a client could not write one handler. They are all 204 now.

A `POST` action that happens to remove something is **not** a DELETE and still
returns `200` with a message — e.g. `POST /api/v1/organizations/{id}/roles/remove/`,
`POST /api/v1/roles/remove-user/`.

#### Malformed ids return 404, not 500

A detail-route id must be numeric. `GET /api/v1/users/abc/` is rejected at the
routing layer and returns a plain **404** (an HTML body, like any unrouted path)
— it does not reach the view. It used to be a `500` with a JSON body, so do not
parse a JSON error out of it.

### Common Errors

**Authentication Errors:**
```json
// Missing authentication
{
  "detail": "Authentication credentials were not provided."
}

// Invalid token
{
  "detail": "Given token not valid for any token type",
  "code": "token_not_valid"
}

// Token expired
{
  "detail": "Token is invalid or expired",
  "code": "token_not_valid"
}
```

**Validation Errors:**
```json
{
  "username": ["This field is required."],
  "email": ["Enter a valid email address."],
  "password": ["This field is required."]
}
```

---

## Testing

### Using Swagger UI

1. Navigate to http://localhost:8000/api/docs/
2. Click "Authorize" button
3. Login to get access token
4. Enter: `Bearer <access_token>`
5. Test endpoints interactively

### Using curl

See examples throughout this document.

### Using Python

```python
import requests

# Base URL
BASE_URL = "http://localhost:8000/api/v1"

# Register
response = requests.post(
    f"{BASE_URL}/auth/register/",
    json={
        "username": "testuser",
        "email": "test@example.com",
        "password": "Test@1234",
        "first_name": "Test",
        "last_name": "User",
    },
)
print(response.json())

# Login
response = requests.post(
    f"{BASE_URL}/auth/token/login/", json={"username": "testuser", "password": "Test@1234"}
)
tokens = response.json()
access_token = tokens["access"]

# Get user data
headers = {"Authorization": f"Bearer {access_token}"}
response = requests.get(f"{BASE_URL}/user/get-single-user/1", headers=headers)
print(response.json())
```

---

## Password Requirements

Passwords must meet the following criteria:

- Minimum 8 characters
- At least one uppercase letter (A-Z)
- At least one lowercase letter (a-z)
- At least one digit (0-9)
- At least one special character (!@#$%^&*()_+-=[]{}|;:,.<>?)

**Valid examples:**
- `SecurePass123!`
- `MyP@ssw0rd`
- `Test1234!`

**Invalid examples:**
- `password` (no uppercase, no digits, no special chars)
- `Pass123` (too short)
- `PASSWORD123!` (no lowercase)

---

## Rate Limiting

Rate limiting is enabled: DRF's `UserRateThrottle` plus `AuthAnonRateThrottle` on the
auth endpoints, configured via `THROTTLE_USER` / `THROTTLE_AUTH` / `THROTTLE_EXPORT`
(see `config/settings.py`). Throttling is per-process and in-memory by default, so
behind multiple workers the effective limit is per worker — put connection-level
limits in the reverse proxy if you need a hard ceiling.

---

## URL conventions

Every module is routed through a DRF router, so the shape is the same for every
resource:

| Method | Path | Meaning |
|---|---|---|
| GET | `/api/v1/{resource}/` | paginated list |
| POST | `/api/v1/{resource}/` | create |
| GET | `/api/v1/{resource}/{id}/` | retrieve |
| PATCH / PUT | `/api/v1/{resource}/{id}/` | update |
| DELETE | `/api/v1/{resource}/{id}/` | delete |
| GET | `/api/v1/{resource}/lookup/` | lean `{id, label}` page (see below) |
| POST | `/api/v1/{resource}/{id}/{action}/` | a named action on one row |

Resource segments are plural. Anything that is not a resource collection keeps a
verb-style path on purpose: `/api/v1/auth/register/`, `/api/v1/auth/token/login/`,
`/health/`.

Two deliberate exceptions worth knowing:

- **`POST /api/v1/users/` is not mapped.** Public self-registration is
  `POST /api/v1/auth/register/`; an admin creating an account uses
  `POST /api/v1/users/invite/`, which sets no password and emails a single-use
  set-password link. Mapping registration onto the collection would have made an
  admin-looking write anonymous.
- **Tasks are only reachable nested**: `GET|POST /api/v1/projects/{project_id}/tasks/`
  and `GET|DELETE /api/v1/tasks/{id}/`. There is no `/api/v1/tasks/` collection,
  because the scope check reads `project_id` from the URL — a flat list would
  return every project's tasks.

---

## Lookup endpoints (dropdowns / typeaheads)

Every resource that can appear in a picker exposes the same lean endpoint, so a
client needs one generic select component rather than one per resource.

```
GET /api/v1/{resource}/lookup/?search=<term>&page=1&page_size=20
```

```json
{
  "links": {"next": null, "previous": null},
  "total_pages": 1,
  "count": 1,
  "current_page": 1,
  "page_size": 20,
  "results": [ {"id": 7, "label": "Apollo"} ]
}
```

Rows are always exactly `{id, label}` — same envelope as any other list.

| Resource | Endpoint | Notes |
|---|---|---|
| Users | `/api/v1/users/lookup/` | label is the person's name, falling back to username. `search` uses the same exact-id / substring / trigram ladder as the user list |
| Roles | `/api/v1/roles/lookup/` | |
| Organizations | `/api/v1/organizations/lookup/` | filtered by the caller's own scope |
| Projects | `/api/v1/projects/lookup/` | filtered by scope; `?organization_id=` narrows within it |
| Provinces | `/api/v1/provinces/lookup/` | public |
| Districts | `/api/v1/districts/lookup/` | `?province=<cbs_code>` |
| Municipalities | `/api/v1/municipalities/lookup/` | `?district=` or `?province=` |
| Wards | `/api/v1/wards/lookup/` | `?municipality=<cbs_code>`; label is `"Ward 12"` — Ward has no name column |

**Permissions.** Each lookup requires the same permission as its full list
(`user_can_view`, `role_can_view`, …). A short list of names is still
information; the geodata layers are public because their lists are.

**Scope isolation.** The organization and project lookups apply the caller's own
`UserRole` restriction, exactly as their lists do. An `organization_id` in the
query string can only *narrow* within what the caller may already see — never
widen it. See `docs/USER_SCOPE.md`.

---

## Pagination

List endpoints support pagination with these parameters:

- `page`: Page number (default: 1)
- `page_size`: Results per page (default: 10)

**Example:**
```bash
curl -H "Authorization: Bearer $ACCESS_TOKEN" \
  "http://localhost:8000/api/v1/users/?page=2&page_size=20"
```

---

## Security Best Practices

1. **Always use HTTPS in production**
2. **Store tokens securely** (not in localStorage for XSS protection)
3. **Implement token refresh** before expiration
4. **Validate all input** on the client and server
5. **Use strong passwords** meeting complexity requirements
6. **Enable CORS** only for trusted domains
7. **Monitor authentication attempts** for suspicious activity
8. **Check permissions** before making requests to protected endpoints

---

## Permission System

This API uses a Role-Based Access Control (RBAC) system with scoped permissions.

### How It Works

1. **Permissions** are atomic actions (e.g., `user_can_view`, `user_can_delete`)
2. **Roles** are collections of permissions (e.g., Manager has `user_can_view` and `user_can_update`) — a role **is** a Django `Group`
3. **Users** are assigned exactly one role (`UserRole` is a `OneToOneField`), either globally or at one registered scope (by default `organization` or `project`)

### Permission Format

All permission codes use underscore format:
- ✅ `user_can_delete`
- ✅ `role_can_assign`
- ✅ `task_can_view`
- ❌ `user.delete` (incorrect format)

### Protected Endpoints

Most endpoints require specific permissions. Common examples:

| Endpoint Category | Required Permission |
|-------------------|-------------------|
| User Management | `user_can_view`, `user_can_create`, `user_can_update`, `user_can_delete`, `user_can_restore`, `user_can_view_deleted`, `user_can_hard_delete` |
| Role Management | `role_can_view`, `role_can_create`, `role_can_update`, `role_can_delete`, `role_can_assign`, `role_can_remove` |
| Permission Management | `permission_can_view` only — create/update/delete are superuser-only, not a grantable permission |

### Error Response for Missing Permissions

```json
{
  "detail": "You do not have permission to perform this action."
}
```

**Status Code:** 403 Forbidden

### Checking User Permissions

To check what role/scope a user holds:
1. Use `GET /api/v1/user-roles/<user_id>/in-scope/?scope_type=&scope_id=` for their role at exactly one scope
2. Use `GET /api/v1/roles/<int:pk>/` to see what permissions that role (by id) has

### Scope-Based Permissions

Scope types come from `settings.RBAC_SCOPE_MODELS` — by default:
- **`global`** — always available; system-wide, no scope check ever runs
- **`organization`** — organization-level (`tenancy.Organization`)
- **`project`** — project-level (`tenancy.Project`)

There is no `campaign` scope in this boilerplate. A user holds exactly one
role at a time (assigning a new one replaces the old), so "Viewer in Project
A AND Manager in Project B" is not expressible for the same user — see
`.claude/rules/rbac.md`, "One role per user".

---

## Support

For issues or questions:
- Check the [SETUP.md](../SETUP.md) guide
- Review [ARCHITECTURE.md](ARCHITECTURE.md) for design patterns
- See [AUTHENTICATION.md](AUTHENTICATION.md) for auth flows
- Read [PERMISSIONS.md](PERMISSIONS.md) for RBAC system details
- Open an issue on the repository
