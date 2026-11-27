# User Scope — Read Before Registering a New Scoped Model

Scoped RBAC (`RBAC_SCOPE_MODELS` + `@require_permission(..., scope=...)`)
answers **"may this user perform this action here?"**. It does **not**
automatically answer **"which rows should this user see?"** — that's a
second, separate mechanism, built per endpoint.

`organization-list/`, `project-list/`, `organization-add/`, and
`project-add/` now have it (`tenancy/services/list_scope.py`) — they were the
first four endpoints that needed it, since they're the shape the scope gate
structurally can't reach (see §1). **Nothing else gets it for free.** This
document is what to know before a project registers a new scope type and
builds the filtering for it.

Companion docs: `docs/PERMISSIONS.md` (the rules), `.claude/rules/rbac.md`
(server-side invariants), `docs/RBAC_CLIENT_CONTRACT.md` (client side),
`local_docs/scope_node_removed.md` (why an earlier, more complex design for
this was rejected).

---

## 1. The gap, precisely

Every request goes through two questions.

| Question | Answered by | Status |
|---|---|---|
| May this user do this, to this one resource? | `@require_permission(..., scope=..., scope_from_url=...)` | **Built and tested** |
| Which rows may they see, in a list? | a filter on each queryset | **Built for organization/project; not built for anything else** |

A user who passes a scope-gated permission check is authorized to *act on* the
one resource named in the URL. Nothing in that check narrows what a **list**
endpoint returns — a list doesn't name a single resource in its URL for the
gate to check against in the first place. `organization-list/` and
`project-list/` used to be exactly this hole (any caller holding
`organization_can_view` got every tenant's organizations back); they're
filtered now, from the caller's own `UserRole`, by
`tenancy/services/list_scope.py` — see §3 for the pattern it follows.

A *new* scoped model's list endpoint starts in the same unfiltered state
those two did. This is not a defect in the scope gate — it is a layer that
sits above it and has to be written per model, because only the model knows
which column ties a row to an organization.

---

## 2. Worked example: what documents used to do

`DocumentData` used to carry its own `scope_type` + `scope_id`, and its list
endpoint filtered on them like this:

```python
# REMOVED — kept here as the shape to avoid
scope_type = request.query_params.get("scope_type", "global")
scope_id = request.query_params.get("scope_id")
results = self.usecase.list_documents(scope_type, scope_id, page, page_size)
```

Documents *were* filtered by scope. But look where the scope came from: **the
query string**. The client said which scope to filter by, and the backend
obliged.

That is a convenience filter, not an isolation boundary:

```http
GET /api/v1/documents/?scope_type=project&scope_id=99
```

Any authenticated user holding `document_can_view` got project 99's documents —
including someone with no role anywhere near project 99. The permission check
passed (they may view documents), and the filter did exactly what it was told.

Worse, it *looked* like tenancy. A reviewer skimming the model would see
`scope_type`/`scope_id` and reasonably assume documents were partitioned. It
also predated and never connected to `UserRole`'s own `scope_type`/`scope_id`
— two vocabularies with the same field names, meaning different things.

**Those fields have been removed** (`document/migrations/0003_*`). Documents are
now an ordinary, unscoped model. That is the honest state: no tenancy, rather
than a half-boundary that reads like one. Note the consequence — document names
are now unique table-wide instead of per scope, because with no scope there is
nothing left to disambiguate two documents called "Budget".

**This remains the shape every future filter must avoid.** The scope must be
derived from the authenticated user's own `UserRole`, or at minimum validated
against what that user can reach — never taken on trust from the caller.

---

## 3. Where the filter's scope comes from

This is the design decision to make before writing any filtering code.

### What you already have

`GET /api/v1/users/me/` returns the user's assignment:

```json
"scope": { "scope_type": "project", "scope_id": 7 }
```

Server-side the same thing is one query:

```python
user_role = UserRole.objects.filter(user_id=user_id).only("scope_type", "scope_id").first()
```

### Option A — derive from `UserRole` at filter time (recommended)

No new column on the user. `UserRole` is already the single source of truth for
where a user sits. This is exactly what `tenancy/services/list_scope.py`
implements for organization/project — the fixed points to notice:

```python
def visible_projects(user):
    if user.is_superuser:
        return Project.objects.all()
    role = UserRole.objects.filter(user=user).first()
    if role is None:
        return Project.objects.none()  # no assignment at all: fail closed
    if role.scope_type == UserRole.SCOPE_GLOBAL:
        return Project.objects.all()
    if role.scope_type == "organization":
        return Project.objects.filter(organization_id=role.scope_id)
    if role.scope_type == "project":
        return Project.objects.filter(id=role.scope_id)
    return Project.objects.none()  # unregistered/stale scope_type
```

`role is None` denies rather than defaulting to unrestricted — the same
fail-closed posture `can_access` takes for a superuser-less caller with no
role at all. Reaching this codepath for a non-superuser with real permissions
would mean their `Group` membership was set by hand (Django admin's Groups
widget, see rules/rbac.md) rather than through the assignment API — worth
noticing, not silently working around with a permissive default.

Cost: one extra lookup per filtered query — the same `UserRole` row the
permission check (if any ran on this request) may have already read; see §7 on
sharing it.

### Option B — denormalize `organization_id` onto `UserProfile`

Copy the organization id onto the user record so filters read it directly with
no extra lookup.

Faster, and it is a legitimate choice — but it is a **second copy of a fact
`UserRole` already holds**, and the two can drift. Every path that changes a
user's role must also update this column, or a user keeps seeing their old
organization's data after being moved.

If you take Option B: `UserRole` stays authoritative, `UserProfile.organization_id`
is projected from it inside the assignment transaction, and a test asserts they
can never disagree.

**Recommendation:** start with Option A. Add Option B only when a measured query
actually needs it — not on the assumption that it will.

---

## 4. Adding a scoped model — the pattern this design uses

There is no hierarchy table to attach to. A scoped model earns its place
deliberately, in one shape:

The walkthrough below uses a hypothetical `Assessment` (a new *assignable*
scope type — step 1 applies). For a real, runnable example of just the
ancestor-column technique (steps 2 and 7) on a model that is **not** itself
an assignable scope, see `tenancy.Task` in this codebase — reachable by both
an organization-scoped and a project-scoped role via its denormalized
`organization_id`/`project_id` columns, without a `RBAC_SCOPE_MODELS` entry
of its own. See `.claude/rules/rbac.md`, "Denormalized ancestor columns".

1. **Register the scope type**, if this model itself should be an assignable
   scope (not every scoped model needs to be — see §6):

   ```python
   # config/settings.py
   RBAC_SCOPE_MODELS = {
       "organization": "tenancy.Organization",
       "project": "tenancy.Project",
       "assessment": "tenancy.Assessment",  # new
   }
   ```

2. **Add a plain FK to every ancestor scope type it should be reachable
   from** — not a shared hierarchy id, a real column per ancestor:

   ```python
   class Assessment(DateTimeStamp):
       project = models.ForeignKey(Project, on_delete=models.CASCADE)
       organization = models.ForeignKey(Organization, on_delete=models.CASCADE)  # denormalized
   ```

   Derive every ancestor from the immediate parent **at create time**, never
   from client input:

   ```python
   Assessment.objects.create(
       name=name,
       project=project,
       organization_id=project.organization_id,  # one hop from the parent
   )
   ```

   Correctness is inductive: because each level derives from its immediate
   parent, a child never walks more than one hop to reach any ancestor, no
   matter how deep the chain gets.

3. **Widen any uniqueness rule** that should be per-tenant, the same as before.

4. **Filter list endpoints from the caller's own `UserRole`** (§3), never from
   a query parameter. Filtering in the repository, not the view, means a new
   endpoint cannot forget.

5. **Cover writes.** Filtering a list but letting `POST` set an arbitrary
   parent FK just moves the leak — validate the caller's role reaches the
   parent (`user.services.scope_access.can_access`) before accepting it.

6. **Test cross-tenant isolation by id**, not only by list contents: a user of
   org A requests org B's row by id and gets 404/403.

7. **Re-parenting.** A write that moves a resource to a different parent must
   recompute **every** denormalized ancestor column, in the same transaction,
   and must re-authorize against the *new* parent. This is where a leak
   appears if forgotten — see `.claude/rules/rbac.md`.

---

## 5. Not every scoped model needs to be in `RBAC_SCOPE_MODELS`

`RBAC_SCOPE_MODELS` lists what a `UserRole.scope_type` can point *at* — the
entities a role gets assigned *to*. A leaf model that is only ever *reached
through* a scope (never itself the target of an assignment) doesn't need an
entry: `user/services/scope_access.can_access` only needs the leaf to carry
the ancestor's `{scope_type}_id` column, which §4 already covers.

Register a model in `RBAC_SCOPE_MODELS` when a project needs to assign a role
**at** that level (e.g. "assessment lead"). Skip it when the model is only
ever filtered or checked as a child of something else.

---

## 6. What is and is not covered by tests

Honest status, so nobody assumes more coverage than exists.

**Tested** (`user/tests/test_scoped_rbac.py`, `tenancy/tests/`):

- `can_access` in every branch — exact match, ancestor-column match, no match,
  unregistered scope_type, no role, superuser bypass ordering
- global roles, one-role-per-user, the Groups sync
- deleting an organization/project clears any `UserRole` scoped to it
- `organization-list/`/`project-list/` filtering and `organization-add/`/
  `project-add/` ownership validation, for every `scope_type`
  (`tenancy/tests/test_list_isolation.py`) — including tampering with the
  `?organization_id=` query param and attempting a cross-org create

**Not tested, because not built:**

- queryset filtering by organization or project on any model *other than*
  Organization/Project themselves — a new scoped model (Task's own list is
  filtered because it's genuinely nested under `/projects/<id>/tasks/`, not
  because filtering is automatic) starts unfiltered

The document scope fields described in §2 are gone, and `document/tests/
test_document_data_entity.py` pins that they are gone rather than merely
unused — so a fork adding tenancy back does it in the shape of §4 instead of
resurrecting the old one.

When a new model's filtering layer lands, its tests belong with the model it
filters — `tenancy/tests/test_list_isolation.py` is the template to follow,
and the cross-tenant isolation case (§4, item 6) is the one that must not be
skipped.

---

## 7. Query cost, and what to optimize (and what not to)

Measured, not estimated — one permission check, cold cache:

| Check | Queries | What they are |
|---|---|---|
| `user_has_permission` (no `scope=` declared) | **3** | `User` fetch, then Django's `has_perm` (direct user perms + group perms — two queries, its own design) |
| + the scope gate, exact match | **+1** | the `UserRole` row |
| + the scope gate, ancestor-column match | **+2** | the `UserRole` row, plus one indexed `.filter(id=..., {type}_id=...).exists()` |

**The scope gate costs at most 2 extra queries**, both indexed. An endpoint
with no `scope=` declared is unchanged from before scoping existed.

### Two queries that look wasteful and are not

- **The `User` re-fetch.** DRF already loaded `request.user`. Skipping it means
  passing a Django model through the domain layer, because `has_perm()` is a
  *method on the instance* — you cannot call it with a bare id. The query is the
  price of domain purity. Keep it.
- **Django's direct-user-permission query.** This project grants everything
  through roles, so `auth_user_user_permissions` is always empty. Avoiding it
  means forking `ModelBackend`, and any future direct grant would then silently
  stop working. Keep it.

Together ≈ 0.5 ms — well under 1% of a typical request. Do not trade
architecture for it.

### What the data-filtering layer adds

`visible_projects()` (§3) re-reads the **same `UserRole` row** the permission
check just read, so a filtered request duplicates one lookup.

**This is the optimization worth doing, and only once filtering exists:**
resolve the user's role once per request and share it between the gate and
the filter.

```python
if not hasattr(request, "_user_role"):
    request._user_role = UserRole.objects.filter(user=request.user).first()
```

Collapses two lookups to one, and costs no architectural principle — it
memoises a value the adapter layer already resolved.

### The bigger lever, before any of this

`CONN_MAX_AGE=0` (Django's default) opens and destroys a PostgreSQL connection
**per request**, and Postgres forks a backend process for each one: typically
5–50 ms, an order of magnitude more than every query above combined.

`.env.prod.sample` already sets `DB_CONN_MAX_AGE=600`. Two things to check when
enabling tenancy at scale:

- Set `CONN_HEALTH_CHECKS = True` — with persistent connections, one closed
  server-side (timeout, restart, failover) will otherwise error on next reuse.
- Keep `workers × containers` under Postgres `max_connections` (default 100).
  Past that, reach for PgBouncer rather than lowering `CONN_MAX_AGE`.

### Caching, with one caveat that is not about performance

- **Resolved role per user in Redis** — collapses the `UserRole` read across
  requests, invalidated on assignment (the assignment path already clears
  Django's in-process cache — the natural hook to extend).
- **Resolved permission sets per user in Redis** — collapses the `has_perm`
  pair, but a revoked role keeps working until the entry expires. That is an
  authorization decision wearing a performance costume. If you do it, invalidate
  on assignment, never rely on TTL alone.

### Rule of thumb

Profile before changing anything: `django-silk` is already installed at
`/silk/`. In practice the permission layer will not be your bottleneck — missing
`select_related` on list endpoints and pagination's `COUNT(*)` on large tables
both cost more than everything measured above.

---

## 8. Summary

1. Scoped permission checks are done, per resource. Data filtering is not.
2. `/me/` already gives you `scope_type`/`scope_id` — no new column is required
   to start filtering.
3. If you denormalize a scope onto a user record anyway, project it from
   `UserRole` in the same transaction and test that they agree.
4. `DocumentData` is unscoped on purpose. Its old scope fields were removed
   because they filtered from a query parameter and so isolated nothing while
   looking like they did.
5. Never derive a filter's scope from a query parameter without checking it
   against the caller's own `UserRole`.
6. A new scoped model gets a real FK to every ancestor it should be reachable
   from, derived from its immediate parent at create time — never a shared
   hierarchy id and never client-supplied.
