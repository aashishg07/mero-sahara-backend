# RBAC — Client Contract

What a frontend or mobile client must send, and what it gets back, for roles and
permissions. Written for the consumer side; the server-side rules live in
`.claude/rules/rbac.md` and `docs/PERMISSIONS.md`.

**Most forks never assign a non-global role and can stop after section 1.**
Sections 2+ describe what changes once a role is scoped — there is no
deployment-wide mode to check first; a client just handles whatever `scope`
comes back.

---

## 1. Permissions

```http
GET /api/v1/users/me/
```

```json
{
  "id": 12,
  "username": "sita",
  "email": "sita@example.com",
  "is_superuser": false,
  "permissions": ["user_can_view", "role_can_view"],
  "scope": null
}
```

`permissions` is a **flat array of codenames**. A user holds exactly one role,
so there is one permission list and it does not vary by scope. Every check
stays this shape:

```ts
const canEdit = user.is_superuser || user.permissions.includes("user_can_update");
```

Superusers get `permissions: []` and `is_superuser: true` — always check the
flag first, or a superuser will appear to have nothing.

> UI gating is **cosmetic**. The backend re-checks every request independently.
> Hiding a button is not authorization.

---

## 2. Where the user's role is assigned

Same `/user/me/` response, `scope` field:

```json
"scope": { "scope_type": "project", "scope_id": 7 }
```

| Value | Meaning |
|---|---|
| `null` | A global role (valid everywhere), or no role at all |
| `{scope_type, scope_id}` | The specific entity the role is scoped to |

There is no parent id to derive and no separate hierarchy request needed — a
project-assigned user's organization is not implied by this response at all.
If a screen needs it, fetch the project: `GET /projects/{scope_id}/`.

`scope_type` is whatever the backend registered in `RBAC_SCOPE_MODELS`
(`"organization"`, `"project"`, or a fork's own addition) — treat it as an
opaque string key, not a fixed enum. Discover the registered set from
`GET /api/v1/site-info/`'s `scope_types` array (public, no auth) rather than
hardcoding it — a fork can add a scope type with no frontend contract change
otherwise required, though it still needs a resource to list *entities* of
that type; `scope_types` only tells you the type exists, not where to fetch
its rows.

---

## 3. Authorization is per-URL, not per-header

There is **no `X-Scope-Id` header** and no client-side mode switch. Which
resource a request concerns is whatever id is already in that request's URL:

```http
GET /api/v1/projects/7/
```

The backend resolves the caller's role and checks it against `7` internally.
A client does nothing extra to make this work — it is not something to opt
into per request, and there is nothing to attach to an axios/Dio interceptor
for it.

### What happens on a mismatch

| Caller's role | Request | Result |
|---|---|---|
| global | anything | granted |
| scoped to organization 3 | `GET /organizations/3/` | granted |
| scoped to organization 3 | `GET /projects/7/` (project 7 is in org 3) | granted |
| scoped to organization 3 | `GET /organizations/8/` | **403** |
| scoped to organization 3 | `GET /organizations/` | **200, results filtered to org 3 only** |
| scoped to organization 3 | `POST /projects/` with `organization_id: 8` | **403** |

Unlike the detail/update/delete routes above, the *collection* routes
(`GET`/`POST /organizations/` and `GET`/`POST /projects/`) don't name a single
existing resource in their URL for the decorator's `scope=` to check — so
each filters/validates by hand instead, from the caller's own role
(`tenancy/services/list_scope.py`), never from a query parameter or body
field on trust. A client should still not assume every list endpoint in a
fork is filtered this way — this is what these four specific endpoints do,
not a general guarantee; see `docs/USER_SCOPE.md` for the pattern to follow
when adding a new scoped model.

---

## 4. The scope hierarchy (tenancy app)

```http
GET /api/v1/organizations/?page_size=100
GET /api/v1/projects/?organization_id=3&page_size=100
```

Both return the standard paginated envelope:

```json
{
  "links": { "next": null, "previous": null },
  "total_pages": 1, "count": 2, "current_page": 1, "page_size": 100,
  "results": [{ "id": 3, "name": "Ministry of Agriculture", "created_at": "...", "updated_at": "..." }]
}
```

> **Read `results`, not the envelope.** Every list endpoint in this API returns
> this shape. Treating the response as an array is the bug that produced
> `roles.map is not a function`.

**`id` here is an ordinary per-table id — Organizations and Projects each have
their own sequence.** An `Organization` and a `Project` can share the same
`id`. Always pair an id with its `scope_type` ("organization"/"project") when
submitting it as a role's scope — never send a bare id alone.

Default `page_size` is 10 and the maximum is 100. A picker that must show every
option should ask for 100 explicitly; beyond that it needs to be searchable.

---

## 5. Assigning a role

```http
POST /api/v1/roles/assign-user/
{ "user_id": 12, "role_id": 4, "scope_type": "organization", "scope_id": 3 }
```

- `scope_type` optional; defaults to `"global"`.
- `scope_id` required unless `scope_type` is `"global"` — and must name an
  entity that actually exists (validated server-side at assignment time).
- A user holds one role, so this **replaces** any previous assignment — it is
  not additive.

Pre-fill the form from the target user rather than presenting a blank one,
which would silently reassign:

```http
GET /api/v1/users/12/
```

```json
{
  "user_id": 12, "username": "sita",
  "role": { "id": 4, "name": "acme_admin" },
  "scope": { "scope_type": "organization", "scope_id": 3 }
}
```

Both are `null` when the user holds no role.

### Which roles to offer

Unfiltered: all of them, `GET /api/v1/roles/`.

Scoped to one organization: filter through —

```http
GET /api/v1/organizations/3/roles/
```

```json
{ "organization_id": 3, "roles": [{ "id": 9, "organization_id": 3, "role_id": 4, "role_name": "acme_admin" }] }
```

Filter by **this list**, never by parsing the `{org}_{role}` name prefix. The
prefix exists because `Group.name` is globally unique (two organizations cannot
both own a role called `admin`) and to keep admin readable — it carries no
authorization meaning.

---

## 6. Response and error shapes

Success payloads are returned unwrapped when no message accompanies them — read
`response.data` directly, not `response.data.data`.

| Status | Meaning for the client |
|---|---|
| `401` | Not authenticated. The interceptor refreshes once, then gives up. |
| `403` | Authenticated but not permitted — wrong permission, or the URL names a resource the caller's scope doesn't reach. Body: `{"message": "Insufficient permissions", "code": 403}` |
| `404` | Resource absent. Also what a disabled signup endpoint returns, deliberately indistinguishable. |
| `409` | Conflict — e.g. re-assigning the identical role at the identical scope. |

A `403` does not tell you *why*, by design. When debugging, check in this
order: is the permission on the role at all → is the user's `scope` what you
expect → does the URL's id actually belong under that scope.

---

## 7. Checklist for a fork adding scoped roles

1. Seed the scope picker's dropdown from `/api/v1/organizations/lookup/` and
   `/api/v1/projects/lookup/` — lean `{id, label}` pages with `?search=`, and
   already filtered to what the caller may see. Use the lookup endpoint rather
   than the full list: the list returns whole rows you do not need, and a fork
   adding a new scope model to `RBAC_SCOPE_MODELS` should give it a matching
   `lookup/` action (see `common/utils/lookup.py`).
2. Submit `scope_type` + `scope_id` together everywhere a scope is needed —
   never a bare id.
3. Pre-select the assign-role form from `/api/v1/users/:id/`'s `role`/`scope`,
   and populate the role field from `/api/v1/roles/lookup/`.
4. Keep permission checks as `permissions.includes(...)` — unchanged, no
   client branching on whether a deployment "uses scoping".
5. Remember list endpoints return `results`, and that most of them are not
   filtered to the caller's scope (section 3) — don't assume otherwise without
   checking the specific endpoint.

## Related

- `.claude/rules/rbac.md` — server-side rules and invariants
- `docs/PERMISSIONS.md` — the permission catalogue
- `docs/USER_SCOPE.md` — the data-filtering gap, and how to close it per model
- `docs/CROSS_ORIGIN_DEPLOYMENT.md` — headers and cookies across domains
