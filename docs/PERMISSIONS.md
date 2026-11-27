# Permissions & RBAC Guide

Comprehensive guide to the Role-Based Access Control (RBAC) system with optional
resource-scoped permissions.

---

## Table of Contents

- [Overview](#overview)
- [Core Concepts](#core-concepts)
- [Architecture](#architecture)
- [Permission Management](#permission-management)
- [Role Management](#role-management)
- [Scoped RBAC](#scoped-rbac)
- [Using Decorators](#using-decorators)
- [API Endpoints](#api-endpoints)
- [Implementation Examples](#implementation-examples)
- [Best Practices](#best-practices)
- [Performance Considerations](#performance-considerations)

---

## Overview

Role-Based Access Control built on Django's own permission system, with
**optional** per-resource scoping for multi-tenant projects.

**The default is unscoped.** Every `UserRole` a fork never assigns a scope to
is `scope_type="global"` — one flat set of permissions, no hierarchy, nothing
extra to configure. That is what most forks run and what everything below
reduces to when a project never adds a scoped model.

### Key Features

- ✅ **Optional scoping**: register a model in `RBAC_SCOPE_MODELS`, nothing to
  flip on for the rest of the app
- ✅ **One decorator**: `@require_permission(...)`, with `scope=`/`scope_from_url=`
  added only where a URL names a single resource
- ✅ **Django-native**: roles are `Group`s, checks go through `has_perm()`
- ✅ **No upward or sideways leakage**: a role scoped to an organization reaches
  its projects (via a registered ancestor column); a role scoped to a project
  reaches nothing else
- ✅ **Clean Architecture**: the domain layer never sees HTTP or scope kwargs

---

## Core Concepts

### 1. **Permissions**

A permission represents a specific action a user can perform.

**Format**: `{resource}_can_{action}` — lowercase, underscores only.

**Examples**:
- `user_can_view` — can view users
- `user_can_delete` — can soft-delete users
- `project_can_create` — can create projects
- `role_can_assign` — can assign roles to users

Codenames live under the `user` app label internally (the `UserProfile` content
type), so `has_perm()` is called as `user.<codename>` — but everywhere in this
API, and in every client, the bare codename is what you use.

### 2. **Roles**

A role is a collection of permissions. A role **is** a Django `Group` — there is
no separate Role table.

**Examples**:
- **Admin**: Full permissions
- **Manager**: Can manage resources within their scope
- **Viewer**: Read-only access
- **Editor**: Can create and edit, but not delete

Note `Group.name` is globally unique. In a scoped deployment where several
organizations each need their own "admin", prefix the names (`acme_admin`) — see
Scoped RBAC below.

### 3. **Scopes**

A scope is the specific resource a permission applies to — an organization, a
project, or whatever else a fork registers.

Scoping is **per-assignment, not per-deployment**. `UserRole` carries two
columns:

| Column | Meaning |
|---|---|
| `scope_type` | `"global"` (default) or a key of `settings.RBAC_SCOPE_MODELS` |
| `scope_id` | the entity's plain id when `scope_type` isn't `"global"`; `NULL` otherwise |

There is no environment variable that switches the whole deployment between
"global" and "scoped" modes. A role is either global or it isn't; both kinds
coexist in the same database, and `has_perm()` runs unconditionally for every
check. The **scope gate** — "does this role's assignment cover *this specific*
resource" — only runs when an endpoint's `@require_permission` call declares
`scope=`/`scope_from_url=`; endpoints that don't declare it are permission-only,
exactly like this boilerplate's original behaviour.

`RBAC_SCOPE_MODELS` (`config/settings.py`) is the registry: each key is a
`scope_type`, each value is the model it names (`"organization":
"tenancy.Organization"`). An empty dict — the `tenancy` app deleted — leaves
only `scope_type="global"` usable; nothing crashes, every scope check just
fails closed. See `.claude/rules/rbac.md` for the full rules and
`docs/RBAC_CLIENT_CONTRACT.md` for the client side.

### 4. **Superuser**

Django superusers bypass **all** permission checks, including the scope gate.

`GET /api/v1/users/me/` returns the `is_superuser` flag. Clients check it first:

- `is_superuser: true` → full access; `permissions` comes back empty, so a
  client that only reads the array would wrongly conclude they have nothing.
- `is_superuser: false` → check `permissions` per feature.

---

## Boilerplate Permissions

32 permissions are seeded by `python manage.py seed_permissions` (idempotent).

| Module | Permission code | Notes |
|--------|----------------|-------|
| user | `user_can_view` | |
| user | `user_can_create` | Gates the admin invite endpoint |
| user | `user_can_update` | Checked inline, not via the decorator |
| user | `user_can_delete` | Soft delete |
| user | `user_can_restore` | Restore soft-deleted user |
| user | `user_can_view_deleted` | Access deleted-users list |
| user | `user_can_hard_delete` | Irreversible. Granted to nobody by default |
| role | `role_can_create` | |
| role | `role_can_view` | |
| role | `role_can_update` | |
| role | `role_can_delete` | |
| role | `role_can_assign` | Assign role to user |
| role | `role_can_remove` | Remove role from user |
| permission | `permission_can_view` | The only grantable permission-module code |
| activity_log | `activity_log_can_view` | |
| document | `document_can_create` | |
| document | `document_can_view` | |
| document | `document_can_edit` | |
| document | `document_can_delete` | |
| dashboard | `dashboard_can_access` | **Retired.** Nothing consults it — the developer console is superuser-only. Left seeded because removing a Permission row is a destructive migration for no benefit |
| siteinfo | `siteinfo_can_update` | Branding and the self-signup toggle |
| tenancy | `organization_can_view` | Optional app; inert unless installed |
| tenancy | `organization_can_create` | |
| tenancy | `organization_can_update` | Rename, and manage the org's roles |
| tenancy | `organization_can_delete` | Deletes every project under it too |
| tenancy | `project_can_view` | |
| tenancy | `project_can_create` | |
| tenancy | `project_can_update` | |
| tenancy | `project_can_delete` | |
| tenancy | `task_can_view` | Leaf below Project; proves ancestor-column reachability |
| tenancy | `task_can_create` | |
| tenancy | `task_can_delete` | |

> **Permission create/update/delete are superuser-only** and deliberately have
> no permission codes. Every codename is hardcoded into a
> `@require_permission(...)` call in source, so minting one at runtime gates
> nothing, and renaming or deleting one silently breaks whatever endpoint
> referenced it. Only `permission_can_view` is grantable — that is what a
> role-editing UI needs.

> **Hard delete is grantable now.** `user_can_hard_delete` replaced the old
> inline superuser check, so a project can delegate permanent deletion to a
> system-admin role. Superusers still pass it automatically.

---

## Architecture

### Database Schema

```
┌─────────────────┐
│   auth_user     │  (Django's User model)
│  - id           │
│  - username     │
│  - is_superuser │
└────────┬────────┘
         │
         ├────────────────────────┐
         │                        │
┌────────▼────────┐    ┌──────────▼─────────┐
│ auth_user_groups│◄───┤   user_userrole    │  ONE ROW PER USER (user is a
│  - user_id      │sync│   - user_id  (1:1) │  OneToOneField)
│  - group_id     │    │   - role_id  ──────┼──┐
└────────┬────────┘    │   - scope_type     │  │  "global" or a
         │             │   - scope_id       │  │  RBAC_SCOPE_MODELS key
         │             └────────────────────┘  │
         │                                     │
┌────────▼────────┐◄───────────────────────────┘
│   auth_group    │  (Roles — a role IS a Group)
│  - id           │
│  - name         │  globally unique -> {org}_{role} convention when scoped
└────────┬────────┘
         │
┌────────▼──────────────────┐
│ auth_group_permissions    │
│  - group_id               │
│  - permission_id          │
└────────┬──────────────────┘
         │
┌────────▼────────┐
│ auth_permission │
│  - id           │
│  - codename     │
└─────────────────┘

scope_type/scope_id are NOT a database FK to anything — the model they name
is resolved at check time via settings.RBAC_SCOPE_MODELS (see
user/services/scope_access.py), because which model a scope_type points at is
a per-project choice, not a fixed table this app can point a FK at.
```

Three things this diagram is trying to say:

1. **`auth_user_groups` is kept in sync with `user_userrole`** by the assignment
   path, in one transaction. Django's `has_perm()` reads groups and never reads
   `user_userrole`, so if these drift the permission check silently disagrees
   with what the assignment screen shows. That sync is the load-bearing
   invariant of the whole design.
2. **One row per user** in `user_userrole` — `user` is a `OneToOneField`.
   Assigning a different role replaces the previous one.
3. **`scope_id` is a bare integer, never trusted as-is.** A `CheckConstraint`
   enforces that it is `NULL` exactly when `scope_type` is `"global"` and set
   otherwise, but nothing at the database level guarantees the entity it names
   still exists. Every check resolves it against the real table
   (`user/services/scope_access.can_access`), so a dangling `scope_id` makes a
   role fail closed rather than pass on stale data. Assignment validates the
   entity exists at write time; the `tenancy` app's delete paths explicitly
   clear any `UserRole` pointing at what they delete.

### Clean Architecture Layers

```
┌─────────────────────────────────────┐
│         Adapter Layer               │
│  - permission_viewsets.py          │
│  - role_viewsets.py                │
│  - user_role_viewsets.py           │
│  - decorators/permission_decorator │
└──────────────┬──────────────────────┘
               │
┌──────────────▼──────────────────────┐
│         Domain Layer                │
│  - permission_check_usecase.py     │
│  - permission_management_usecase.py│
│  - role_management_usecase.py      │
└──────────────┬──────────────────────┘
               │
┌──────────────▼──────────────────────┐
│         Port Layer                  │
│  - permission_port.py (interfaces) │
└──────────────┬──────────────────────┘
               │
┌──────────────▼──────────────────────┐
│     Infrastructure Layer            │
│  - permission_repo.py              │
│    (Django ORM implementation)      │
│  - user/services/scope_access.py   │
│    (the scope gate, called from     │
│     the decorator directly)         │
└─────────────────────────────────────┘
```

---

## Permission Management

### Creating Permissions

Superuser only — see the note above on why this has no permission code.

**Via API:**
```bash
POST /api/v1/permissions/
Content-Type: application/json
Authorization: Bearer <token>

{
  "code": "project_can_archive",
  "description": "Can archive projects"
}
```

**Via Django Shell** (what `seed_permissions.py` itself does):
```python
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from user.models import UserProfile

content_type = ContentType.objects.get_for_model(UserProfile)

Permission.objects.create(
    codename="project_can_archive", name="Can archive projects", content_type=content_type
)
```

### Listing Permissions

**Via API:**
```bash
GET /api/v1/permissions/
Authorization: Bearer <token>
```

**Response:**
```json
{
  "status": "success",
  "data": [
    {
      "id": 1,
      "code": "user_can_view",
      "description": "Can view user list and profiles"
    },
    {
      "id": 2,
      "code": "user_can_delete",
      "description": "Can soft-delete users"
    }
  ]
}
```

### Updating Permissions

Superuser only. Only `description` is editable — `code` cannot be changed.

**Via API:**
```bash
PATCH /api/v1/permissions/10/
Content-Type: application/json
Authorization: Bearer <token>

{
  "description": "Updated description"
}
```

### Deleting Permissions

Superuser only.

**Via API:**
```bash
DELETE /api/v1/permissions/10/
Authorization: Bearer <token>
```

**⚠️ Warning**: Deleting a permission removes it from all roles.

---

## Role Management

### Creating Roles

Create takes only `name`/`description` — permissions are assigned separately.

**Via API:**
```bash
POST /api/v1/roles/
Content-Type: application/json
Authorization: Bearer <token>

{
  "name": "Project Manager",
  "description": "Manages projects and their tasks"
}
```

**Via Django Shell:**
```python
from django.contrib.auth.models import Group, Permission

# Create role
role = Group.objects.create(name="Project Manager")

# Add permissions
perms = Permission.objects.filter(
    codename__in=["project_can_view", "project_can_create", "project_can_update"]
)
role.permissions.set(perms)
```

### Assigning Permissions to a Role

**Via API:**
```bash
POST /api/v1/roles/5/permissions/
Content-Type: application/json
Authorization: Bearer <token>

{
  "permission_codes": [
    "project_can_view",
    "project_can_create",
    "project_can_update",
    "task_can_view"
  ]
}
```

This **replaces** the role's full permission set with the list given, it does
not append to the existing one.

### Assigning Roles to Users

**Via API** (the only correct way):
```bash
POST /api/v1/roles/assign-user/
Content-Type: application/json
Authorization: Bearer <token>

{
  "user_id": 5,
  "role_id": 3,
  "scope_type": "global",    // default; omit for a global role
  "scope_id": null
}
```

A user holds exactly one role, so this **replaces** any previous assignment
rather than adding to it.

**Via Django shell**, use the repository — never the ORM directly:
```python
from user.db.repository.permission_repo import PermissionRepository

PermissionRepository().assign_role_to_user(user_id=5, role_id=3)
```

> **Do not write `user.groups.add(role)`.** It updates `auth_user_groups`
> without touching `user_userrole`, so the two disagree: the assignment screen
> shows nothing while `has_perm()` grants the role anyway. The repository writes
> both in one transaction and clears Django's per-request permission cache. The
> same caveat applies to the Groups widget in Django admin.

---

## Scoped RBAC

Scoping is opt-in **per endpoint**, not per deployment: an endpoint gates on a
scope only when it declares `scope=`/`scope_from_url=` on `@require_permission`.
Everything else in this boilerplate behaves exactly as it always has.

### The scope gate

```
1. Is the user a superuser?                       -> yes: granted, stop
2. Does user.has_perm("user.<codename>") pass?    -> no:  denied, stop
3. Did this endpoint declare scope=/scope_from_url=? -> no: granted, stop
4. Does the caller's UserRole assignment cover the resource named by
   scope_from_url (a URL kwarg)?
```

Step 4 is `user.services.scope_access.can_access(role, model, resource_id)`:

| Caller's `UserRole` | Resource | Result |
|---|---|---|
| `scope_type="global"` | anything | granted |
| `scope_type=T, scope_id=N` | the `T` entity `N` itself | granted |
| `scope_type=T, scope_id=N` | a model with an `{T}_id` column equal to `N` | granted |
| `scope_type=T, scope_id=N` | anything else | **denied** |
| `scope_type` not in `RBAC_SCOPE_MODELS` (stale/removed) | anything | **denied** |
| no `UserRole` row at all | anything | **denied** |

Being in the right scope never conjures a permission the role lacks; step 2 has
already had to pass.

### Reachability is a column, not a walk

A scope-checked model is reachable from a role in exactly one of two ways:

1. **It is the scope entity itself** — an org-scoped role checked against
   `Organization` compares `scope_id` directly.
2. **It carries a column named `{scope_type}_id`** — an org-scoped role checked
   against `Project` (which has `organization_id`) runs one indexed
   `.filter(id=..., organization_id=...).exists()`.

There is no tree to walk and no fixed depth limit: a fork adds a new level by
registering a new `RBAC_SCOPE_MODELS` entry and giving the new model whichever
ancestor `_id` columns it needs to be reached from (denormalized onto the model
directly, derived from its immediate parent at create time — see
`docs/USER_SCOPE.md`). An organization-scoped role reaches every project under
it, including ones created after the assignment, because the check queries live
data rather than a set computed at assignment time.

### Assigning a scoped role

```http
POST /api/v1/roles/assign-user/
{ "user_id": 12, "role_id": 4, "scope_type": "organization", "scope_id": 7 }
```

- `scope_type` is `"global"` (default) or a key of `RBAC_SCOPE_MODELS`.
- `scope_id` is required unless `scope_type` is `"global"`, and must name an
  entity that actually exists — validated at assignment time, since the column
  isn't database-FK-backed.
- A user holds **one** role, so this replaces any previous assignment.
- The same call syncs `user.groups` to the assigned role.

The `/api/v1/user-roles/` endpoints do the same thing with a scoped-first shape:

```http
POST /api/v1/user-roles/assign/    { user_id, role_id, scope_type?, scope_id? }
POST /api/v1/user-roles/remove/    { user_id, role_id, scope_type?, scope_id? }
GET  /api/v1/user-roles/{user_id}/in-scope/?scope_type=organization&scope_id=7
GET  /api/v1/user-roles/scope-users/?scope_type=organization&scope_id=7
```

Both read endpoints answer **"what is assigned exactly here"**, not "who may act
here". A user whose role sits on the parent organization can act on a project
but is not listed against it — that is the permission check's question.

### Building the hierarchy

The concrete models live in the optional `tenancy` app:

```http
POST /api/v1/organizations/   { "name": "Ministry of Agriculture" }
POST /api/v1/projects/             { "name": "Crop Survey", "organization_id": 3 }
```

Both are ordinary models with ordinary AutoField ids — `Organization` and
`Project` each have their own id sequence, so an id alone does not say which
table it came from. Always pair an id with its `scope_type` when submitting a
scope.

Deleting an organization removes its projects (a database `CASCADE`) and any
`UserRole` scoped to the organization or one of those projects (explicit,
application-level cleanup — see `tenancy/db/repository/tenancy_repo.py`, since
`scope_id` carries no database FK for a cascade to follow).

### Per-organization roles

Roles are Django `Group` rows in one global namespace, and `Group.name` is
unique — so two organizations cannot both own a role called `admin`. Two
mechanisms follow, and they are easy to confuse:

| Mechanism | What it does | What it is not |
|---|---|---|
| `{org}_{role}` naming (`acme_admin`) | Satisfies the unique constraint; keeps admin readable | Not a filter, not isolation — nothing parses the prefix |
| `OrganizationRole` table | The filter: which roles an organization may assign | Not a hard boundary — Group rows stay global |

```http
GET  /api/v1/organizations/3/roles/
POST /api/v1/organizations/3/roles/add/     { "role_id": 4 }
POST /api/v1/organizations/3/roles/remove/  { "role_id": 4 }
```

Filter role pickers through that list. Because Group rows remain global, the
assignment path must also validate a chosen role against the target
organization — the listing filter alone is not a security boundary.

---

## Using Decorators

Two decorators ship with the boilerplate. That is the complete list.

```python
from common.decorators import require_permission, require_superuser
```

### `require_permission(code, scope=None, scope_from_url=None)`

The permission check, for every endpoint. `code` is always checked via
`has_perm()`. Passing `scope`/`scope_from_url` adds the scope gate above,
checked against the URL kwarg named by `scope_from_url`.

```python
@action(detail=False, methods=["post"])
@require_permission("user_can_create")
def create_user(self, request): ...


@action(detail=True, methods=["get"])
@require_permission("project_can_view", scope="project", scope_from_url="pk")
def project_detail(self, request, pk=None): ...
```

Resolving the caller's `UserRole` and calling `scope_access.can_access` happens
inside the decorator, which is the adapter layer's job — the domain layer below
never sees a scope kwarg or a URL.

Returns `401` when unauthenticated, `403` when either check fails — both via
`APIResponse`, so the body matches every other error in this API.

### `require_superuser`

For endpoints whose effect is meaningless or dangerous as a grantable
permission. Currently: permission create/update/delete.

```python
@action(detail=False, methods=["post"])
@require_superuser
def create_permission(self, request): ...
```

Deliberately a decorator returning `APIResponse.forbidden(...)`, **not** a DRF
`BasePermission` — the latter raises DRF's own `PermissionDenied`, whose body is
shaped differently from every other 403 here.

### Removed

`require_permission_in_scope` no longer exists. It inferred a scope type from
the *name* of a URL kwarg (`project_id` → `project`), had zero call sites, and
the split it created — two decorators, two usecase methods, two repository
paths — is precisely why scoped RBAC was unreachable in practice.
`scope=`/`scope_from_url=` on the single decorator above replaced it.

`require_any_permission` / `require_all_permissions` were removed earlier. For
OR/AND logic, call the repository inline and branch explicitly:

```python
from user.db.repository.permission_repo import PermissionRepository

repo = PermissionRepository()
if repo.user_has_permission(uid, "a") or repo.user_has_permission(uid, "b"):
    ...
```

### Programmatic check

```python
repo.user_has_permission(user_id, "user_can_delete")  # has_perm() only
```

```python
from user.models import UserRole
from user.services.scope_access import can_access
from tenancy.models import Project

role = UserRole.objects.filter(user_id=user_id).first()
can_access(role, Project, project_id)  # the scope gate, called directly
```

There is no single method that does both — they are two different questions,
asked separately (see "The scope gate" above).

---
## API Endpoints

Permission codes are bare codenames (`role_can_view`), not dotted paths.

### Permission Management

| Method | Endpoint | Description | Required |
|--------|----------|-------------|----------|
| POST | `/api/v1/permissions/` | Create permission | **superuser** |
| GET | `/api/v1/permissions/` | List permissions | `permission_can_view` |
| GET | `/api/v1/permissions/{pk}/` | Get one permission | `permission_can_view` |
| PATCH | `/api/v1/permissions/{pk}/` | Update description (`PUT` accepted as an alias) | **superuser** |
| DELETE | `/api/v1/permissions/{pk}/` | Delete permission | **superuser** |

### Role Management

| Method | Endpoint | Description | Required |
|--------|----------|-------------|----------|
| POST | `/api/v1/roles/` | Create role | `role_can_create` |
| GET | `/api/v1/roles/` | List roles | `role_can_view` |
| GET | `/api/v1/roles/{pk}/` | Get role | `role_can_view` |
| PATCH | `/api/v1/roles/{pk}/` | Update description | `role_can_update` |
| POST | `/api/v1/roles/{pk}/permissions/` | Set role's permissions | `role_can_update` |
| DELETE | `/api/v1/roles/{pk}/` | Delete role | `role_can_delete` |
| POST | `/api/v1/roles/assign-user/` | Assign a user's role | `role_can_assign` |
| POST | `/api/v1/roles/remove-user/` | Remove a user's role | `role_can_remove` |

### Scoped Assignment

| Method | Endpoint | Description | Required |
|--------|----------|-------------|----------|
| POST | `/api/v1/user-roles/assign/` | Assign role at a scope | `role_can_assign` |
| POST | `/api/v1/user-roles/remove/` | Remove role at a scope | `role_can_remove` |
| GET | `/api/v1/user-roles/{user_id}/in-scope/?scope_type=&scope_id=` | Role assigned exactly here | `role_can_view` |
| GET | `/api/v1/user-roles/scope-users/?scope_type=&scope_id=` | Users assigned exactly here | `role_can_view` |

### Organizations & Projects (optional app)

| Method | Endpoint | Description | Required |
|--------|----------|-------------|----------|
| GET | `/api/v1/organizations/` | List organizations | `organization_can_view` + filtered to caller's scope |
| POST | `/api/v1/organizations/` | Create organization | `organization_can_create` + global roles only |
| GET | `/api/v1/organizations/{pk}/` | Get organization | `organization_can_view` + scoped to `pk` |
| PATCH | `/api/v1/organizations/{pk}/` | Rename | `organization_can_update` + scoped to `pk` |
| DELETE | `/api/v1/organizations/{pk}/` | Delete org + its projects | `organization_can_delete` + scoped to `pk` |
| GET | `/api/v1/organizations/{pk}/roles/` | Roles available to org | `role_can_view` + scoped to `pk` |
| POST | `/api/v1/organizations/{pk}/roles/add/` | Make role available | `organization_can_update` + scoped to `pk` |
| POST | `/api/v1/organizations/{pk}/roles/remove/` | Withdraw role | `organization_can_update` + scoped to `pk` |
| GET | `/api/v1/projects/?organization_id=` | List projects | `project_can_view` + filtered to caller's scope |
| POST | `/api/v1/projects/` | Create project | `project_can_create` + `organization_id` validated against caller's scope |
| GET | `/api/v1/projects/{pk}/` | Get project | `project_can_view` + scoped to `pk` |
| PATCH | `/api/v1/projects/{pk}/` | Rename | `project_can_update` + scoped to `pk` |
| DELETE | `/api/v1/projects/{pk}/` | Delete project | `project_can_delete` + scoped to `pk` |
| GET | `/api/v1/projects/{project_id}/tasks/` | List tasks under a project | `task_can_view` + scoped to `project_id` |
| POST | `/api/v1/projects/{project_id}/tasks/` | Create task under a project | `task_can_create` + scoped to `project_id` |
| GET | `/api/v1/tasks/{pk}/` | Get one task | `task_can_view` + scope-checked manually |
| DELETE | `/api/v1/tasks/{pk}/` | Delete a task | `task_can_delete` + scope-checked manually |

Task is a leaf one level below Project — not itself a `RBAC_SCOPE_MODELS` key
(nothing is ever assigned a role scoped to a task), added specifically to
prove denormalized-ancestor reachability past one hop: `task_detail`/
`task_delete` are reachable by both an organization-scoped role (via Task's
`organization_id`) and a project-scoped role (via `project_id`), same
endpoint, two different `can_access` branches. See `.claude/rules/rbac.md`,
"Denormalized ancestor columns".

"scoped to `pk`" means the endpoint also runs the scope gate against the id in
the URL — an org-scoped or project-scoped caller can only reach their own
entity through it. `organization-list`/`organization-add`/`project-list`/
`project-add` don't name a single existing resource in a URL kwarg, so the
decorator's `scope=` can't check them — each filters/validates by hand
instead, via `tenancy/services/list_scope.py`, deriving the restriction from
the caller's own `UserRole` rather than the decorator. See `docs/USER_SCOPE.md`
for the pattern (Option A) this follows, and for what a *new* scoped model
still has to build itself.

---

## Implementation Examples

### Example 1: Global mode (the default)

No hierarchy, nothing scope-related to configure. This is the majority case.

```python
# Give a role its permissions, then give a user that role.
role = Group.objects.create(name="editor")
role.permissions.set(Permission.objects.filter(codename__in=["user_can_view", "document_can_edit"]))

PermissionRepository().assign_role_to_user(user_id=5, role_id=role.id)
```

```python
@action(detail=False, methods=["get"])
@require_permission("document_can_view")
def list_documents(self, request): ...
```

Nothing else to configure. No `UserRole` row anywhere carries a non-global
scope.

### Example 2: One organization, several projects

```
Ministry of Agriculture   (Organization id 3)
├── Crop Survey           (Project id 7)
└── Irrigation Audit      (Project id 8)
```

```python
orgs = OrganizationUseCase(OrganizationRepository())
projects = ProjectUseCase(ProjectRepository())

ministry = orgs.create("Ministry of Agriculture")  # id 3
survey = projects.create("Crop Survey", ministry.id)  # id 7, organization_id=3
```

Assign an organization-level role once; it covers both projects, and any project
added later, because the check queries `Project.objects.filter(id=..., organization_id=3)`
live rather than a set computed at assignment time:

```python
PermissionRepository().assign_role_to_user(
    user_id=5, role_id=admin.id, scope_type="organization", scope_id=ministry.id
)
```

That user's `GET /api/v1/projects/7/` (`scope="project",
scope_from_url="pk"`) resolves via `Project`'s `organization_id` column and
grants.

A project-only user gets the narrow assignment instead:

```python
PermissionRepository().assign_role_to_user(
    user_id=9, role_id=member.id, scope_type="project", scope_id=survey.id
)
```

They can act on Crop Survey, but not on the Ministry (upward) and not on
Irrigation Audit (sideways) — their role names `project`/`7` exactly, which
doesn't match `Organization` at all and doesn't match Irrigation Audit's id.

### Example 3: A system administrator

```python
PermissionRepository().assign_role_to_user(user_id=1, role_id=sysadmin.id)
# scope_type defaults to "global", scope_id stays None
```

A global role is valid at every scope. Use it for people whose job is the
platform rather than one tenant.

### Example 4: Per-organization roles

`Group.name` is globally unique, so prefix them:

```python
acme_admin = Group.objects.create(name="acme_admin")
globex_admin = Group.objects.create(name="globex_admin")

OrganizationRoleUseCase(OrganizationRoleRepository()).add(acme.id, acme_admin.id)
```

Then the assign-role UI filters through `organization-roles/{id}/` rather than
parsing the prefix — the prefix satisfies the unique constraint and aids
readability, nothing more.

### What is NOT expressible

A user holds **one** role at **one** scope. So "viewer of the organization, but
admin of one project inside it" cannot be represented: a role at the
organization applies equally to every project under it.

Workarounds, in order of preference:

1. Assign at the project and accept no organization-level access.
2. Assign at the organization with a role whose permissions are the union — but
   that grants those permissions on *every* project under it.
3. Fork `UserRole` to `unique(user, scope_type, scope_id)` if mixed levels are
   genuinely needed — a bigger change than it sounds, since the Groups-sync
   invariant currently assumes one role per user.

---

## Best Practices

### Grant the narrowest scope that works

An organization-level role is convenient but reaches every project beneath it,
forever, including ones that do not exist yet. Prefer a project-level
assignment when that is what the person actually does.

### Never write `user.groups` directly

`auth_user_groups` is a projection of `user_userrole`, maintained by the
assignment path. Writing it by hand — in a shell, a data migration, a fixture,
or the Django admin Groups widget — makes `has_perm()` reflect a role the
assignment table does not know about.

Always: `PermissionRepository().assign_role_to_user(...)`.

### Register a scope type deliberately, not casually

Adding a key to `RBAC_SCOPE_MODELS` makes every `UserRole` with that
`scope_type` meaningful the moment it exists — there is no separate switch to
flip. Before registering one, make sure any model it should reach carries the
`{scope_type}_id` column the gate expects (see `docs/USER_SCOPE.md`).

### Remember scoping is authorization, not filtering

Passing the scope gate does **not** filter querysets. A list endpoint on an
organization-owned model still returns every tenant's rows unless it was
explicitly filtered. That work is per-model and per-endpoint, and it is the most
common way a multi-tenant deployment leaks data.

**`docs/USER_SCOPE.md` is required reading before adding a scoped model.** It
covers where a filter's scope must come from, why a scope taken from a query
parameter is a convenience filter rather than a boundary, the denormalized
ancestor-column pattern this design relies on, and what to test.

### Keep permission codes in code

Every codename is hardcoded in a `@require_permission(...)` call. Add new ones
to `seed_permissions.py` alongside the code that checks them, and re-run the
command — never mint them through the API at runtime.

### Superuser first, in every client check

```ts
const allowed = user.is_superuser || user.permissions.includes("user_can_update");
```

Superusers receive `permissions: []`; a client that only reads the array will
conclude they have no access at all.

---

## Performance Considerations

### Query cost

| Check | Queries |
|---|---|
| `user_has_permission` (has_perm only) | User fetch + Django's `has_perm()` (cached on the user instance for the rest of the request) |
| + the scope gate (`can_access`), exact match (resource IS the scope entity) | + one `UserRole` row read — no further query, the comparison is in Python |
| + the scope gate, ancestor match (resource reachable via `{scope_type}_id`) | + one `UserRole` row read, + one indexed `.filter(id=..., {scope_type}_id=...).exists()` |

No joins across a hierarchy and no recursion at any depth — the gate is always
at most one extra indexed lookup beyond the `UserRole` read, regardless of how
many scope types are registered.

### Indexes that matter

```python
# UserRole
models.Index(fields=["scope_type", "scope_id"], name="userrole_scope_idx")
# user is a OneToOneField — Django gives it a unique index for free
```

Each scope model registered in `RBAC_SCOPE_MODELS` should index any
`{scope_type}_id` ancestor column other models are reached through (Django
already indexes a `ForeignKey` by default, which is where such a column
normally comes from).

### Django's permission cache

`has_perm()` memoises the resolved permission set on the user instance for the
lifetime of the request. That is why the assignment path clears
`_perm_cache`/`_group_perm_cache` after changing groups — otherwise a check
later in the same request answers from the pre-assignment state.

### Listing users at a scope

```python
UserRole.objects.select_related("user", "role").filter(scope_type="organization", scope_id=7)
```

Direct assignments only. Someone whose role sits on the parent organization can
act here but is not in this list — resolving "everyone who may act at this node"
means also querying the parent explicitly.

---

## Summary

This RBAC system provides:

✅ **Flexibility**: register any model as a new scope level, no fixed hierarchy
✅ **Security**: no automatic fallback prevents permission elevation
✅ **Performance**: leverages Django's built-in caching, at most one extra
   indexed lookup per scoped check
✅ **Clean Architecture**: framework-independent domain logic
✅ **Extensibility**: easy to add new scopes and permissions

**Next Steps:**
- Read [AUTHENTICATION.md](AUTHENTICATION.md) for auth flows
- Review [ARCHITECTURE.md](ARCHITECTURE.md) for design patterns
- Explore [API_REFERENCE.md](API_REFERENCE.md) for all endpoints

---

**Need Help?** Check the troubleshooting section in [SETUP.md](../SETUP.md) or review the implementation in the `user/` module.
