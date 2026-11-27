# User, Permission, Role, and Scoped Role Workflows

This document explains the request payloads, required fields, accepted data types, expected responses, and likely error cases for user management, permission management, role management, and scoped role assignment for user, permission, global role, and scoped role.


Authenticated endpoints accept the configured JWT bearer token or cookie-based authentication. RBAC-protected endpoints can also return:

```json
{
  "message": "Authentication required"
}
```

This happens with HTTP `401` when the request has no authenticated user.

```json
{
  "message": "Insufficient permissions"
}
```

This happens with HTTP `403` when the authenticated user does not have the permission required by the endpoint. Superusers bypass permission checks.

DRF serializer errors are normalized by the global exception handler:

```json
{
  "message": "This field is required.",
  "code": 400
}
```

The exact `message` is the first serializer validation error.

---

## Shared Field Rules

### Permission code

Accepted type: `string`

Required format:

- Lowercase letters, numbers, and underscores only.
- Cannot start or end with `_`.
- Maximum length: `100`.
- Recommended naming: `feature_can_action`, for example `user_can_delete`, `role_can_create`.

Common validation failures:

```json
{ "message": "Permission code cannot be empty" }
{ "message": "Permission code must contain only lowercase letters, numbers, and underscores: User.Delete" }
{ "message": "Permission code cannot start or end with underscore: user_can_delete_" }
{ "message": "Permission code too long (max 100 chars): ..." }
```

### Permission description

Accepted type: `string`

Rules:

- Required when creating or updating a permission.
- Cannot be empty or whitespace.
- Maximum length: `255`.

Common validation failures:

```json
{ "message": "Permission description cannot be empty" }
{ "message": "Permission description too long (max 255 chars)" }
```

### Role name

Accepted type: `string`

Rules:

- Required when creating a role.
- Cannot be empty or whitespace.
- Maximum length: `100`.
- Reserved names are not allowed: `superuser`, `admin`, `system`.

Common validation failures:

```json
{ "message": "Role name cannot be empty" }
{ "message": "Role name too long (max 100 chars): ..." }
{ "message": "Cannot use reserved role name: admin" }
```

### Scope

Accepted `scope_type` values come from `settings.RBAC_SCOPE_MODELS` plus the
always-available `"global"` — by default:

```json
["global", "organization", "project"]
```

There is no `campaign` scope in this boilerplate; add one only if your
project registers it in `RBAC_SCOPE_MODELS`.

Scope rules:

- `global` scope must use `scope_id: null` or omit `scope_id`.
- `organization` and `project` scopes require an integer `scope_id`.
- The `user-role-in-scope`/`user-role-scope-users` lookup endpoints are an
  **exact match** — querying a project never returns a role assigned at its
  parent organization. The scope *gate* (`can_access`, used by
  `@require_permission(..., scope=...)`) is different: an organization-scoped
  role DOES reach every project under it, via that project's `organization_id`
  column — see `.claude/rules/rbac.md`, "Reachability is a column, not a walk".

Common validation failures:

```json
{ "message": "Global scope cannot have a scope_id" }
{ "message": "project scope must have a scope_id" }
{ "message": "scope_type is required" }
{ "message": "scope_id must be an integer" }
```

---

## User Workflows

### Create user

Endpoint:

```http
POST /api/v1/auth/register/
```

This endpoint creates a user account. The same creation serializer is also wired in `UserViewSet.create`, although the URL file shown in this codebase exposes user read/delete routes rather than a direct user create route.

Request body:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `username` | `string` | Yes | Minimum 3 characters. Cannot be blank. Must be unique. |
| `email` | `string` | Yes | Must contain `@`. Must be unique. |
| `password` | `string` | Yes | Minimum 8 chars, uppercase, lowercase, digit, special char. |
| `first_name` | `string` | Yes | Cannot be only whitespace when provided. |
| `last_name` | `string` | Yes | Cannot be only whitespace when provided. |

Example request:

```json
{
  "username": "johndoe",
  "email": "john@example.com",
  "password": "SecurePass123!",
  "first_name": "John",
  "last_name": "Doe"
}
```

Success response: HTTP `201`

```json
{
  "id": 1,
  "username": "johndoe",
  "email": "john@example.com",
  "first_name": "John",
  "last_name": "Doe",
  "is_active": true,
  "message": "User created successfully"
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `400` | `Username required` | `username` is empty or whitespace. |
| `400` | `Username must be at least 3 characters` | `username` has fewer than 3 characters. |
| `400` | `Invalid email` | `email` does not contain `@`. |
| `400` | `Password must be at least 8 characters` | Password is too short. |
| `400` | `Password must contain at least one uppercase letter` | Password has no uppercase character. |
| `400` | `Password must contain at least one lowercase letter` | Password has no lowercase character. |
| `400` | `Password must contain at least one digit` | Password has no number. |
| `400` | `Password must contain at least one special character` | Password has no character from `!@#$%^&*(),.?":{}|<>`. |
| `409` or application error | Email already exists | The email is already used by another user. |
| `409` or application error | User already exists | The username is already used by another user. |

### List/search users

Endpoint:

```http
GET /api/v1/users/
```

Query parameters:

| Field | Type | Required | Default | Notes |
| --- | --- | --- | --- | --- |
| `search` | `string` | No | `null` | Numeric search matches exact user ID. 1-2 chars uses contains search. 3+ chars uses trigram similarity over username, email, first name. |
| `page` | `integer` | No | `1` | Invalid, zero, or negative values become `1`. |
| `page_size` | `integer` | No | `10` | Clamped to min `1`, max `100`; invalid values become `10`. |

Success response: HTTP `200`

```json
{
  "links": {
    "next": null,
    "previous": null
  },
  "total_pages": 1,
  "count": 1,
  "current_page": 1,
  "page_size": 10,
  "results": [
    {
      "id": 1,
      "user_id": 1,
      "username": "johndoe",
      "email": "john@example.com",
      "first_name": "John",
      "last_name": "Doe",
      "gender": "Male",
      "phone": null,
      "office_number": null,
      "address": null
    }
  ]
}
```

Notes:

- The actual fields in `results` are generated from `UserProfile.objects.values()` and may include model columns such as `created_at`, `updated_at`, and `is_deleted`.
- Soft-deleted users are hidden by the default manager.

### Get single user

Endpoint:

```http
GET /api/v1/users/{user_id}/
```

Path parameters:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `user_id` | `integer` | Yes | Django `auth_user.id`, not `UserProfile.id`. |

Success response: HTTP `200`

```json
{
  "user_id": 1,
  "username": "johndoe",
  "email": "john@example.com",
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
  "thumbnail": null
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `404` | `User not found` | No active `UserProfile` exists for the given `user_id`. |

### Soft delete user

Endpoint:

```http
DELETE /api/v1/users/{user_id}/
```

Path parameters:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `user_id` | `integer` | Yes | Django `auth_user.id`. |

Success response: HTTP `204`, empty body.

Current behavior:

- If the user profile does not exist, the repository silently ignores it and the endpoint still returns `204`.
- Soft delete sets `UserProfile.is_deleted = true` and `auth_user.is_active = false`.

### List deleted users

Endpoint:

```http
GET /api/v1/users/deleted/
```

Access: requires `user_can_view_deleted` permission. Superusers bypass automatically.

Query parameters are the same as list/search users:

| Field | Type | Required | Default |
| --- | --- | --- | --- |
| `search` | `string` | No | `null` |
| `page` | `integer` | No | `1` |
| `page_size` | `integer` | No | `10`, max `100` |

Success response: HTTP `200`

```json
{
  "links": {
    "next": null,
    "previous": null
  },
  "total_pages": 1,
  "count": 1,
  "current_page": 1,
  "page_size": 10,
  "results": [
    {
      "id": 1,
      "user_id": 1,
      "username": "johndoe",
      "email": "john@example.com",
      "is_deleted": true
    }
  ]
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `401` | `Authentication credentials were not provided.` | No authenticated user. |
| `403` | `You do not have permission to perform this action.` | Authenticated user is not staff/admin. |

### Restore deleted user

Endpoint:

```http
POST /api/v1/users/{user_id}/restore/
```

Access: requires `user_can_restore` permission. Superusers bypass automatically.

Request body: none.

Success response: HTTP `200`

```json
{
  "user_id": 1,
  "username": "johndoe",
  "email": "john@example.com",
  "message": "User restored successfully"
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `404` | `User not found or already active` | No `UserProfile` exists for the ID in the all-with-deleted queryset. |
| `403` | `You do not have permission to perform this action.` | Authenticated user lacks `user_can_restore` permission. |

### Hard delete user

Endpoint:

```http
DELETE /api/v1/users/{user_id}/hard-delete/
```

Access: **superuser only** (`is_superuser=True`). Not delegatable via RBAC — this operation is irreversible.

Request body: none.

Success response: HTTP `200`

```json
{
  "message": "User 1 has been permanently deleted from the database. This operation cannot be undone."
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `404` | `User not found` | No active or deleted `UserProfile` exists for the given `user_id`. |
| `403` | `You do not have permission to perform this action.` | Authenticated user is not a superuser. |

---

## Permission Workflows

Only `permission_can_view` is a grantable permission. Create/update/delete
are **superuser only** (`@require_superuser`) — deliberately not a codename,
since every permission code is hardcoded into a `@require_permission(...)`
call in source, so minting one at runtime gates nothing.

| Endpoint | Required |
| --- | --- |
| Create permission | superuser |
| List permissions | `permission_can_view` |
| Get permission | `permission_can_view` |
| Update permission | superuser |
| Delete permission | superuser |

### Create permission

Endpoint:

```http
POST /api/v1/permissions/
```

Request body:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `code` | `string` | Yes | Lowercase letters, numbers, underscores only. Max `100`. Immutable after creation. |
| `description` | `string` | Yes | Non-empty. Max `255`. |

Example request:

```json
{
  "code": "project_can_archive",
  "description": "Can archive projects"
}
```

Success response: HTTP `201`

```json
{
  "id": 12,
  "code": "project_can_archive",
  "description": "Can archive projects",
  "message": "Permission created successfully"
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `400` | `Permission code cannot be empty` | `code` is empty or whitespace. |
| `400` | `Permission code must contain only lowercase letters, numbers, and underscores: ...` | `code` contains uppercase, hyphen, dot, or another invalid character. |
| `400` | `Permission description cannot be empty` | `description` is empty or whitespace. |
| `409` | `Permission 'project_can_archive' already exists` | A permission with the same code exists for the `UserProfile` content type. |
| `403` | `Superuser access required` | Caller is not a superuser. |

### List permissions

Endpoint:

```http
GET /api/v1/permissions/
```

Request body: none.

Success response: HTTP `200`

```json
{
  "status": "success",
  "data": [
    {
      "id": 1,
      "code": "permission_can_view",
      "description": "Can view permissions"
    },
    {
      "id": 2,
      "code": "role_can_create",
      "description": "Can create roles"
    }
  ]
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `403` | `Insufficient permissions` | User lacks `permission_can_view`. |

### Get permission

Endpoint:

```http
GET /api/v1/permissions/{pk}/
```

Path parameters:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `pk` | `integer` | Yes | Django `auth_permission.id` — **not** the codename. |

Success response: HTTP `200`

```json
{
  "id": 1,
  "code": "user_can_delete",
  "description": "Can soft-delete users"
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `404` | `Permission not found` | No permission exists with that id. |
| `403` | `Insufficient permissions` | User lacks `permission_can_view`. |

### Update permission

Endpoint:

```http
PATCH /api/v1/permissions/{pk}/
```

Path parameters:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `pk` | `integer` | Yes | Django `auth_permission.id`. |

Request body:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `description` | `string` | Yes | Non-empty. Max `255`. Code cannot be changed. |

Example request:

```json
{
  "description": "Can delete user accounts"
}
```

Success response: HTTP `200`

```json
{
  "id": 1,
  "code": "user_can_delete",
  "description": "Can delete user accounts",
  "message": "Permission updated successfully"
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `400` | `Permission description cannot be empty` | `description` is empty or whitespace. |
| `400` | `Permission description too long (max 255 chars)` | `description` exceeds 255 characters. |
| `404` | `Permission with id '1' not found` | No permission exists with that ID for the `UserProfile` content type. |
| `403` | `Superuser access required` | Caller is not a superuser. |

### Delete permission

Endpoint:

```http
DELETE /api/v1/permissions/{pk}/
```

Path parameters:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `pk` | `integer` | Yes | Django `auth_permission.id`. |

Request body: none.

Success response: HTTP `204 No Content` — empty body.

- Previously `200` with `{"message": "Permission deleted successfully"}`. Every
  DELETE in this API answers 204 now; do not read a message off it.
- Deleting a permission removes it from `auth_permission`; group-permission links cascade.

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `404` | `Permission not found` | No permission exists with that ID for the `UserProfile` content type. |
| `403` | `Superuser access required` | Caller is not a superuser. |

---

## Role Workflows

Unscoped roles are backed by Django `Group`. Permissions are backed by Django `Permission` rows for the `UserProfile` content type.

Role endpoints require authentication and specific RBAC permissions:

| Endpoint | Required permission |
| --- | --- |
| Create role | `role_can_create` |
| List role | `role_can_view` |
| Get role | `role_can_view` |
| Update role | `role_can_update` |
| Delete role | `role_can_delete` |
| Assign role to user | `role_can_assign` |
| Remove role from user | `role_can_remove` |

### Create role

Takes `name`/`description` only — permissions are attached in a **separate**
call (see "Assign permissions to role" below), not at creation.

Endpoint:

```http
POST /api/v1/roles/
```

Request body:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `name` | `string` | Yes | Non-empty, max `100`, not `superuser`, `admin`, or `system`. |
| `description` | `string` | Yes | Max `255`. Echoed back in this response, but Django `Group` has no description column — it is **not** persisted; `get_role`/`list_roles` always return `""` for it. |

Example request:

```json
{
  "name": "Project Manager",
  "description": "Can manage project records"
}
```

Success response: HTTP `201`

```json
{
  "id": 3,
  "name": "Project Manager",
  "description": "Can manage project records",
  "message": "Role created successfully"
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `400` | `Role name cannot be empty` | `name` is empty or whitespace. |
| `400` | `Cannot use reserved role name: admin` | `name` is one of the reserved role names. |
| `409` | `Role 'Project Manager' already exists` | A Django group with the same name exists. |
| `403` | `Insufficient permissions` | User lacks `role_can_create`. |

### List roles

Endpoint:

```http
GET /api/v1/roles/
```

Query parameters: `page` (default `1`), `page_size` (default `10`, max `100`).

Success response: HTTP `200` — the standard paginated envelope:

```json
{
  "links": { "next": null, "previous": null },
  "total_pages": 1,
  "count": 1,
  "current_page": 1,
  "page_size": 10,
  "results": [
    {
      "id": 1,
      "name": "Project Manager",
      "description": "",
      "permission_codes": ["project_can_view", "project_can_update"]
    }
  ]
}
```

Notes:

- `description` is always `""` here — `Group` has no description column.

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `403` | `Insufficient permissions` | User lacks `role_can_view`. |

### Get role

Endpoint:

```http
GET /api/v1/roles/{pk}/
```

Path parameters:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `pk` | `integer` | Yes | Django `auth_group.id`. |

Success response: HTTP `200`

```json
{
  "id": 1,
  "name": "Project Manager",
  "description": "",
  "permission_codes": [
    "project_can_view",
    "project_can_update"
  ]
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `404` | `Role not found` | No Django group exists with that ID. |
| `403` | `Insufficient permissions` | User lacks `role_can_view`. |

### Update role

Description only — the role's name can never be changed (it's the
identifier), and permissions are updated via the separate endpoint below.

Endpoint:

```http
PATCH /api/v1/roles/{pk}/
```

Path parameters:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `pk` | `integer` | Yes | Django `auth_group.id`. |

Request body:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `description` | `string` | Yes | Max `255`. Echoed back but not persisted (see Create role). |

Example request:

```json
{
  "description": "Updated project manager description"
}
```

Success response: HTTP `200`

```json
{
  "id": 1,
  "name": "Project Manager",
  "description": "Updated project manager description",
  "message": "Role updated successfully"
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `400` | `Role description too long (max 255 chars)` | `description` exceeds 255 characters. |
| `404` | `Role with ID '1' not found` | No group exists with that ID. |
| `403` | `Insufficient permissions` | User lacks `role_can_update`. |

### Assign permissions to role

**Replaces** the role's full permission set with the list given — it does
not append to whatever the role already had.

Endpoint:

```http
POST /api/v1/roles/{pk}/permissions/
```

Path parameters:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `pk` | `integer` | Yes | Django `auth_group.id`. |

Request body:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `permission_codes` | `array<string>` | Yes | Full replacement set. May be empty (clears all permissions). Unknown codes are skipped, not rejected. |

Example request:

```json
{
  "permission_codes": ["project_can_view", "project_can_update", "project_can_delete"]
}
```

Success response: HTTP `200`

```json
{
  "id": 1,
  "name": "Project Manager",
  "description": "",
  "permission_codes": ["project_can_view", "project_can_update", "project_can_delete"],
  "message": "Permissions assigned successfully"
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `404` | `Role with ID '1' not found` | No group exists with that ID. |
| `403` | `Insufficient permissions` | User lacks `role_can_update`. |

### Delete role

Endpoint:

```http
DELETE /api/v1/roles/{pk}/
```

Path parameters:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `pk` | `integer` | Yes | Django `auth_group.id`. |

Request body: none.

Success response: HTTP `204 No Content` — empty body.

- Previously `200` with `{"message": "Role deleted successfully"}`. Every DELETE
  in this API answers 204 now; do not read a message off it.
- Deleting a role deletes the Django group. Group permission links and user-group links cascade.

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `404` | `Role not found` | No Django group exists with that ID. |
| `403` | `Insufficient permissions` | User lacks `role_can_delete`. |

### Assign unscoped role to user

Endpoint:

```http
POST /api/v1/roles/assign-user/
```

This assigns a Django group to `auth_user.groups`. It is not scoped.

Request body:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `user_id` | `integer` | Yes | Django `auth_user.id`. |
| `role_id` | `integer` | Yes | Django `auth_group.id`. |

Example request:

```json
{
  "user_id": 1,
  "role_id": 3
}
```

Success response: HTTP `200`

```json
{
  "message": "Role assigned to user successfully"
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `400` | `Failed to assign role. User or role not found.` | The user ID or group ID does not exist. |
| `400` | `This field is required.` | `user_id` or `role_id` is missing. |
| `400` | `A valid integer is required.` | `user_id` or `role_id` is not an integer. |
| `403` | `Insufficient permissions` | User lacks `role_can_assign`. |

### Remove unscoped role from user

Endpoint:

```http
POST /api/v1/roles/remove-user/
```

Request body:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `user_id` | `integer` | Yes | Django `auth_user.id`. |
| `role_id` | `integer` | Yes | Django `auth_group.id`. |

Example request:

```json
{
  "user_id": 1,
  "role_id": 3
}
```

Success response: HTTP `200`

```json
{
  "message": "Role removed from user successfully"
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `400` | `Failed to remove role. User or role not found.` | The user ID or group ID does not exist. |
| `400` | `This field is required.` | `user_id` or `role_id` is missing. |
| `400` | `A valid integer is required.` | `user_id` or `role_id` is not an integer. |
| `403` | `Insufficient permissions` | User lacks `role_can_remove`. |

---

## Scoped Role Workflows

Scoped roles are stored in `user_userrole` and are separate from Django's unscoped `auth_user_groups`.

Use scoped role workflows when a user needs a role only inside one context:

- Global: `scope_type = "global"`, `scope_id = null`
- Organization: `scope_type = "organization"`, `scope_id = <organization id>`
- Project: `scope_type = "project"`, `scope_id = <project id>`

(There is no `campaign` scope in this boilerplate — `scope_type` values come
from `settings.RBAC_SCOPE_MODELS`, which registers only `organization` and
`project` by default.)

Scoped endpoints require authentication and specific RBAC permissions:

| Endpoint | Required permission |
| --- | --- |
| Assign scoped role | `role_can_assign` |
| Remove scoped role | `role_can_remove` |
| User roles in scope | `role_can_view` |
| Scope users | `role_can_view` |

### Assign scoped role to user

Endpoint:

```http
POST /api/v1/user-roles/assign/
```

Request body:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `user_id` | `integer` | Yes | Django `auth_user.id`. |
| `role_id` | `integer` | Yes | Django `auth_group.id`. |
| `scope_type` | `string` | No | One of `global` (default), `organization`, `project`. |
| `scope_id` | `integer` or `null` | Conditional | Required for non-global scopes. Must be absent or `null` for global scope. |

Example request for a project role:

```json
{
  "user_id": 123,
  "role_id": 3,
  "scope_type": "project",
  "scope_id": 456
}
```

Example request for a global scoped role:

```json
{
  "user_id": 123,
  "role_id": 3,
  "scope_type": "global",
  "scope_id": null
}
```

Success response: HTTP `201`

```json
{
  "id": 7,
  "user_id": 123,
  "role_id": 3,
  "scope_type": "project",
  "scope_id": 456,
  "created_at": "2026-04-29T10:15:30.123456+05:45",
  "updated_at": "2026-04-29T10:15:30.123456+05:45",
  "message": "Role ID '3' assigned successfully"
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `400` | `Global scope cannot have a scope_id` | `scope_type` is `global` and `scope_id` is not `null`. |
| `400` | `project scope must have a scope_id` | `scope_type` is non-global and `scope_id` is missing or `null`. |
| `400` | `Global scope cannot have a scope_id` or `<scope_type> scope must have a scope_id` | The assign serializer creates a `UserRoleEntity`; invalid or mismatched scope values fail during entity validation. |
| `404` | `User with id 123 not found` | No Django user exists with `user_id`. |
| `404` | `Role with id 3 not found` | No Django group exists with `role_id`. |
| `409` | `User 123 already has role ID '3' in project scope` | The same user, role, scope type, and scope ID already exists. |
| `403` | `Insufficient permissions` | User lacks `role_can_assign`. |

### Remove scoped role from user

Endpoint:

```http
POST /api/v1/user-roles/remove/
```

Request body:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `user_id` | `integer` | Yes | Django `auth_user.id`. |
| `role_id` | `integer` | Yes | Django `auth_group.id`. |
| `scope_type` | `string` | No | One of `global` (default), `organization`, `project`. |
| `scope_id` | `integer` or `null` | No | Use `null` or omit for global; use integer for non-global. |

Example request:

```json
{
  "user_id": 123,
  "role_id": 3,
  "scope_type": "project",
  "scope_id": 456
}
```

Success response: HTTP `200`

```json
{
  "message": "Role ID '3' removed successfully"
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `400` | `"invalid" is not a valid choice.` | `scope_type` is not one of the accepted values. |
| `400` | `A valid integer is required.` | `user_id`, `role_id`, or `scope_id` is not an integer. |
| `404` | `Role assignment not found` | No matching scoped role assignment exists. |
| `403` | `Insufficient permissions` | User lacks `role_can_remove`. |

### Get a user's roles in a scope

Endpoint:

```http
GET /api/v1/user-roles/{user_id}/in-scope/?scope_type=project&scope_id=456
```

Path parameters:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `user_id` | `integer` | Yes | Django `auth_user.id`. |

Query parameters:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `scope_type` | `string` | No | Defaults to `global`. One of `global`, `organization`, `project`. |
| `scope_id` | `integer` | Conditional | Omit for global scope. Required by business meaning for non-global scopes, though this read endpoint does not enforce it beyond integer conversion. |

Success response: HTTP `200`

```json
{
  "user_id": 123,
  "scope_type": "project",
  "scope_id": 456,
  "roles": [
    {
      "id": 7,
      "user_id": 123,
      "role_id": 3,
      "scope_type": "project",
      "scope_id": 456,
      "created_at": "2026-04-29T10:15:30.123456+05:45",
      "updated_at": "2026-04-29T10:15:30.123456+05:45"
    }
  ]
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `400` | `scope_type is required` | Query string does not include `scope_type`. |
| `400` | `scope_id must be an integer` | Query string includes a non-integer `scope_id`. |
| `403` | `Insufficient permissions` | User lacks `role_can_view`. |

Current behavior:

- If `scope_type` is invalid but present, the query returns an empty list rather than a validation error.
- If the user does not exist, the query returns an empty `roles` list.

### Get all users with roles in a scope

Endpoint:

```http
GET /api/v1/user-roles/scope-users/?scope_type=project&scope_id=456
```

Query parameters:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `scope_type` | `string` | No | Defaults to `global`. One of `global`, `organization`, `project`. |
| `scope_id` | `integer` | Conditional | Omit for global scope. Required by business meaning for non-global scopes, though this read endpoint does not enforce it beyond integer conversion. |

Success response: HTTP `200`

```json
{
  "scope_type": "project",
  "scope_id": 456,
  "users": [
    {
      "user_id": 123,
      "role_id": 3,
      "scope_type": "project",
      "scope_id": 456,
      "created_at": "2026-04-29T10:15:30.123456+05:45",
      "updated_at": "2026-04-29T10:15:30.123456+05:45"
    }
  ]
}
```

Likely errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `400` | `scope_type is required` | Query string does not include `scope_type`. |
| `400` | `scope_id must be an integer` | Query string includes a non-integer `scope_id`. |
| `403` | `Insufficient permissions` | User lacks `role_can_view`. |

Current behavior:

- If `scope_type` is invalid but present, the query returns an empty list rather than a validation error.

---

## Scoped Permission Checking Workflow

There is a single decorator, `require_permission`, with an optional second
check — not a dedicated `require_permission_in_scope` decorator (that one was
removed; it inferred `scope_type` from a URL kwarg's *name*, had zero call
sites, and the two-decorator split it created is what left scoped RBAC
unreachable in practice — see `.claude/rules/rbac.md`).

Runtime behavior of `@require_permission(code, scope=..., scope_from_url=...)`:

1. The request must be authenticated.
2. `has_perm(code)` must pass first — a role that has the scope but lacks the
   permission itself is still denied. Superusers pass both this and step 3
   automatically.
3. If the decorator did **not** pass `scope=`, nothing further runs — this is
   the common case, most endpoints look like this.
4. If it did pass `scope=`/`scope_from_url=`, `user.services.scope_access.can_access(role, model, resource_id)` runs, where `model` is the one registered
   for `scope` in `settings.RBAC_SCOPE_MODELS` and `resource_id` is read from
   the named URL kwarg:
   - The caller's role is `"global"` → granted, no query.
   - The resource **is** the scoped entity itself → granted iff `role.scope_id == resource_id`.
   - The resource has a `{scope_type}_id` column → granted iff that column equals `role.scope_id` (queried live, not from a cached set — this is why an organization-scoped role reaches every project under it, present and future).
   - Otherwise, or if `scope` isn't a registered key → **denied**.
   - No `UserRole` row at all → **denied** (superusers bypass this call entirely, checked separately, before it).

Example (a real one from this codebase):

```python
@require_permission("project_can_delete", scope="project", scope_from_url="pk")
def project_delete(self, request, pk=None): ...
```

To pass this check, a non-superuser must have a `UserRole` row like one of:

```json
{"user_id": 123, "role_id": 3, "scope_type": "project", "scope_id": 456}
```
```json
{"user_id": 123, "role_id": 3, "scope_type": "organization", "scope_id": 12}
```

(the second one works if project `456` belongs to organization `12`), and
role `3` must include the `project_can_delete` permission.

Errors:

| Status | Message | How it happens |
| --- | --- | --- |
| `401` | `Authentication required` | No authenticated user is present. |
| `403` | `Insufficient permissions` | `has_perm(code)` failed. |
| `403` | `Insufficient permissions` | `has_perm(code)` passed but the scope gate denied — no matching `UserRole`, wrong scope, or `scope` not registered in `RBAC_SCOPE_MODELS`. |

**The scope gate never filters a list.** It authorizes acting on one named
resource in a URL kwarg — it has no opinion about `GET .../list/` endpoints,
which is why those are filtered by hand instead (see `docs/USER_SCOPE.md`
and `tenancy/services/list_scope.py`).

---

## Recommended Setup Flow

1. Create permissions with `/api/v1/permissions/` (superuser only — most projects just use the ones already seeded by `seed_permissions`).
2. Create a role with `/api/v1/roles/`, then attach permission codes via `/api/v1/roles/{pk}/permissions/`.
3. For a global role, assign it with `/api/v1/roles/assign-user/` (or `/api/v1/user-roles/assign/` with `scope_type` omitted — both write the same `UserRole` row and sync `user.groups`).
4. For a scoped role, assign it with `/api/v1/user-roles/assign/`, passing `scope_type`/`scope_id`.
5. Verify a user's assignment at one scope with `/api/v1/user-roles/{user_id}/in-scope/`.
6. Verify members of a scope with `/api/v1/user-roles/scope-users/`.

Important distinction:

- `/api/v1/roles/assign-user/` and `/api/v1/user-roles/assign/` both write the same `UserRole` table — there is no separate "global" vs "scoped" storage. A user holds exactly one role at a time either way (`UserRole.user` is a `OneToOneField`); assigning a new one replaces the old.
- `@require_permission(code)` alone checks only `has_perm(code)` — no scope involved.
- `@require_permission(code, scope=..., scope_from_url=...)` checks `has_perm(code)` **and** the scope gate (`can_access`) against the resource named in the URL. See "Scoped Permission Checking Workflow" above.
