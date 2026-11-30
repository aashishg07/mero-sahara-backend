"""Who may do what to which parent.

The single place that answers "can this user do X for parent P?". Every parent-
scoped endpoint (requests, quotations, tasks, invoices, timeline, emergencies)
goes through here, so one family can never see another's parents (SRS §4.3).

Two independent sources, unioned:
  1. Family path   — an active membership in a family actively linked to the
                     parent, with the permission code (role default + overrides).
  2. Parent-user   — the parent's own login, via ParentUserAccess flags only.
"""

from apps.families import permissions as fp
from apps.families.models import FamilyMembership

from .models import Parent, ParentFamily, ParentUserAccess

_PARENT_FLAG_TO_CODES = {
    "can_request_services": [fp.REQUEST_SERVICES],
    "can_view_tasks": [fp.VIEW_TASKS],
    "can_confirm_arrival": [fp.CONFIRM_ARRIVAL],
    "can_confirm_completion": [fp.CONFIRM_COMPLETION],
    "can_approve_quotations": [fp.APPROVE_QUOTATIONS],
    "can_make_payments": [fp.MAKE_PAYMENTS, fp.VIEW_INVOICES],
}


def parent_user_codes(access: ParentUserAccess) -> set[str]:
    codes = {fp.VIEW_PARENT, fp.VIEW_QUOTATIONS}
    for flag, mapped in _PARENT_FLAG_TO_CODES.items():
        if getattr(access, flag):
            codes.update(mapped)
    return codes


def parent_permissions(user, parent_id) -> set[str]:
    codes: set[str] = set()
    for access in ParentUserAccess.objects.filter(
        parent_id=parent_id, user=user, revoked_at__isnull=True, parent__is_active=True
    ):
        codes |= parent_user_codes(access)
    family_ids = ParentFamily.objects.filter(
        parent_id=parent_id, status=ParentFamily.Status.ACTIVE, parent__is_active=True
    ).values_list("family_id", flat=True)
    memberships = FamilyMembership.objects.filter(
        user=user, family_id__in=list(family_ids), status=FamilyMembership.Status.ACTIVE
    ).prefetch_related("permission_overrides")
    for m in memberships:
        codes |= fp.membership_permissions(m)
    return codes


def has_parent_permission(user, parent_id, code) -> bool:
    return code in parent_permissions(user, parent_id)


def accessible_parents(user, code=fp.VIEW_PARENT):
    """Parent queryset the user may act on with `code`.

    Resolved in a fixed number of queries (memberships, links, parent-logins)
    however many parents the user can reach — list endpoints call this on every
    request, so it must not cost a query per parent.
    """
    memberships = {
        m.family_id: fp.membership_permissions(m)
        for m in FamilyMembership.objects.filter(
            user=user, status=FamilyMembership.Status.ACTIVE
        ).prefetch_related("permission_overrides")
    }
    allowed: dict[int, set[str]] = {}
    for parent_id, family_id in ParentFamily.objects.filter(
        family_id__in=list(memberships), status=ParentFamily.Status.ACTIVE
    ).values_list("parent_id", "family_id"):
        allowed.setdefault(parent_id, set()).update(memberships[family_id])
    for access in ParentUserAccess.objects.filter(user=user, revoked_at__isnull=True):
        allowed.setdefault(access.parent_id, set()).update(parent_user_codes(access))
    ids = [pid for pid, codes in allowed.items() if fp.VIEW_PARENT in codes and code in codes]
    return Parent.objects.filter(pk__in=ids, is_active=True)


def require_parent_permission(user, parent_id, code) -> Parent:
    """Return the parent, or raise 404 (no access at all) / 403 (access, wrong right)."""
    from common.exceptions import ForbiddenException, ObjectNotFoundException

    codes = parent_permissions(user, parent_id)
    if fp.VIEW_PARENT not in codes:
        raise ObjectNotFoundException("Parent not found")
    if code not in codes:
        raise ForbiddenException("You do not have permission to do this")
    return Parent.objects.get(pk=parent_id)


def family_for_parent_action(user, parent_id, code):
    """Family through which `user` may perform `code` for this parent.

    Used to pick which family owns a new request/invoice. Parent-login users
    have no membership, so the family comes from the parent's active links.
    """
    links = ParentFamily.objects.filter(
        parent_id=parent_id, status=ParentFamily.Status.ACTIVE
    ).select_related("family")
    return [link.family for link in links]
