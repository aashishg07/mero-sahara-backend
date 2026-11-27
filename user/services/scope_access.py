"""
The scope gate: does this role's assignment cover this specific resource?

Separate from PermissionCheckUseCase.user_has_permission on purpose. That
answers "does this role grant this permission at all" via Django's has_perm()
and never touches a scope. This answers a narrower, second question — reached
only when @require_permission declares `scope=`/`scope_from_url=` — for
exactly the resource named in the URL.

RBAC_SCOPE_MODELS (config/settings.py) is the only registry: scope_type
"organization" -> "tenancy.Organization", etc. A scope_type not in it (the
tenancy app deleted, or a role naming a level that no longer exists) makes
every check for that role fail closed, never raise.
"""

from functools import lru_cache

from django.apps import apps
from django.conf import settings


@lru_cache(maxsize=1)
def _scope_models() -> dict[str, type]:
    """
    scope_type -> model class, from RBAC_SCOPE_MODELS.

    Cached: this is one dict lookup per registered scope type, resolved once
    per process, not once per request. An empty RBAC_SCOPE_MODELS (the
    tenancy app deleted) correctly leaves only "global" roles able to pass
    the gate.
    """
    return {
        scope_type: apps.get_model(label)
        for scope_type, label in settings.RBAC_SCOPE_MODELS.items()
    }


def scope_model(scope_type: str) -> type | None:
    """The model registered for this scope_type, or None if it isn't one."""
    return _scope_models().get(scope_type)


def _scope_type_of(model: type) -> str | None:
    """
    The scope_type this model itself IS, if any.

    Looked up in the registry rather than guessed from the class name —
    deriving "project" from `Project.__name__.lower()` works only by
    coincidence and breaks the moment a fork adds e.g. `WorkPackage`.
    """
    return next((s for s, m in _scope_models().items() if m is model), None)


def _has_attname(model: type, attname: str) -> bool:
    """
    Concrete column check via `_meta`, not `hasattr`.

    `hasattr` would also be true for an unrelated property or method of the
    same name; this only matches an actual database column (an ancestor FK's
    `*_id` attname), which is what the query below needs to exist.
    """
    return any(f.attname == attname for f in model._meta.fields)


def user_can_access(user, model: type, resource_id) -> bool:
    """can_access for a Django user, with the superuser bypass applied.

    can_access takes a UserRole and requires the caller to have handled the
    superuser case first, because a superuser may hold no UserRole at all and
    role=None always denies. Callers that start from a request user rather than
    a role kept re-deriving that sequence themselves — including from the
    adapter layer, which is not allowed to query models directly.

    Args:
        user: the request user.
        model: the Django model resource_id belongs to.
        resource_id: that row's id.

    Returns:
        True if the user may act on this resource.
    """
    from user.models import UserRole

    if user.is_superuser:
        return True
    role = UserRole.objects.filter(user_id=user.id).first()
    return can_access(role, model, resource_id)


def can_access(role, model: type, resource_id) -> bool:
    """
    May this role act on `resource_id`, a row of `model`?

    One indexed, single-table lookup at most — the ancestor column is found
    by convention (scope_type "organization" -> field "organization_id",
    which Django's FK naming already gives), so there is no ownership
    registry to maintain alongside RBAC_SCOPE_MODELS.

    Args:
        role: the caller's UserRole, or None. MUST be resolved with the
            superuser bypass already applied by the caller — a superuser may
            hold no UserRole at all, so `role=None` here always denies, and
            calling this before checking `is_superuser` would lock them out.
        model: the Django model `resource_id` belongs to (e.g. the model
            behind the URL kwarg the decorator's `scope_from_url` names).
        resource_id: that row's id, typically a URL kwarg and therefore a
            str — coerced to int here so `role.scope_id == resource_id`
            cannot silently fail on a type mismatch ("7" != 7).

    Returns:
        True if the role's assignment reaches this resource.
    """
    if role is None:
        return False
    if role.scope_type == role.SCOPE_GLOBAL:
        return True

    resource_id = int(resource_id)

    if _scope_type_of(model) == role.scope_type:
        # The resource IS the scope entity itself — exact match, no query.
        return role.scope_id == resource_id

    if role.scope_type not in _scope_models():
        # Stale or unknown scope_type (its app was deleted, or a level was
        # renamed/removed). Fail closed rather than raise.
        return False

    field = f"{role.scope_type}_id"
    if not _has_attname(model, field):
        # This model isn't reachable from that scope type at all.
        return False

    # `.objects` is each model's default manager. On a soft-delete model that
    # excludes deleted rows — deliberate: a soft-deleted scope entity must
    # not go on granting access through a role still pointed at it.
    return model.objects.filter(id=resource_id, **{field: role.scope_id}).exists()
