"""
What a caller's own UserRole restricts them to, for the two endpoint shapes
that @require_permission's scope=/scope_from_url= can't check (a flat list,
or a create whose target doesn't exist yet) — see tenancy_viewsets.py's
module docstring and docs/USER_SCOPE.md.

This is authorization/business logic, not view plumbing, so it does not live
in the viewset (a view's job is parse -> call -> log -> respond). It also
cannot live in tenancy's domain/usecase layer: that layer must stay free of
Django/ORM imports (rules/architecture.md), and resolving "this caller's
UserRole" is inherently an ORM lookup. `user/services/scope_access.py`'s
can_access() sits in exactly this position for the single-resource case; this
module is its sibling for the list/create case, scoped to tenancy because the
"a project scope implies its organization" translation is tenancy-specific
knowledge that user/ must not have.
"""

from dataclasses import dataclass

from tenancy.models import Project
from user.models import UserRole

DENIED = object()  # sentinel: caller may see/create nothing


@dataclass(frozen=True)
class ListScope:
    denied: bool = False
    organization_id: int | None = None  # set -> restricted to this one organization
    project_id: int | None = None  # set -> restricted to this one project


UNRESTRICTED = ListScope()


def resolve_list_scope(user) -> ListScope:
    """
    The caller's restriction, straight from their UserRole. Never derived
    from anything the client sent — a query param or body field is only ever
    validated against this, never a substitute for it.
    """
    if user.is_superuser:
        return UNRESTRICTED

    role = UserRole.objects.filter(user_id=user.id).first()
    if role is None:
        return ListScope(denied=True)
    if role.scope_type == UserRole.SCOPE_GLOBAL:
        return UNRESTRICTED
    if role.scope_type == "organization":
        return ListScope(organization_id=role.scope_id)
    if role.scope_type == "project":
        return ListScope(project_id=role.scope_id)
    return ListScope(denied=True)  # stale/unregistered scope_type: fail closed


def organization_filter(scope: ListScope):
    """
    The organization_id to filter organization-list/ by.

    Returns None for "unrestricted", DENIED for "show nothing", or an int —
    a project-scoped caller resolves to their project's own organization, so
    an org-scoped and a project-scoped user both correctly see their one org.
    """
    if scope.denied:
        return DENIED
    if scope.project_id is not None:
        project = Project.objects.filter(id=scope.project_id).only("organization_id").first()
        return project.organization_id if project else DENIED
    return scope.organization_id


def project_filter(scope: ListScope, requested_organization_id: int | None):
    """
    The (organization_id, project_id) to filter project-list/ by, given what
    the client asked for as a narrowing.

    Returns DENIED, or a (organization_id, project_id) pair — exactly one of
    which is set — to pass straight to ProjectUseCase.list().
    """
    if scope.denied:
        return DENIED
    if scope.project_id is not None:
        return (None, scope.project_id)
    if scope.organization_id is not None:
        if (
            requested_organization_id is not None
            and requested_organization_id != scope.organization_id
        ):
            return DENIED  # asked for an org that isn't theirs: no rows, not an error
        return (scope.organization_id, None)
    return (requested_organization_id, None)  # unrestricted: honor whatever they asked for


def can_create_organization(scope: ListScope) -> bool:
    """Only an unrestricted (global/superuser) caller may mint a new root organization."""
    return scope == UNRESTRICTED


def can_create_project(scope: ListScope, target_organization_id: int) -> bool:
    """
    A global caller may target any organization. An organization-scoped
    caller may only target their own. A project-scoped caller has no
    organization-level standing — creating a project isn't "acting on" the
    one project they're scoped to — so they're always denied here.
    """
    if scope == UNRESTRICTED:
        return True
    return scope.organization_id == target_organization_id
