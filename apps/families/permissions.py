"""Family permission model (SRS §4.2).

`Configurable` cells in the SRS table default to False and can be switched on
per member through a FamilyPermission override. The owner always holds every
permission and cannot be overridden.
"""

from .models import FamilyMembership

VIEW_PARENT = "view_parent"
EDIT_PARENT = "edit_parent"
INVITE_MEMBERS = "invite_members"
REQUEST_SERVICES = "request_services"
VIEW_QUOTATIONS = "view_quotations"
APPROVE_QUOTATIONS = "approve_quotations"
MAKE_PAYMENTS = "make_payments"
VIEW_TASKS = "view_tasks"
MANAGE_PERMISSIONS = "manage_permissions"
# Not in the SRS table; needed by flows the SRS describes elsewhere.
MANAGE_PARENT_ACCESS = "manage_parent_access"  # §4.4/§8.4 grant parent access
CONFIRM_HOURS = "confirm_hours"  # §4.13 customer confirmation step
VIEW_INVOICES = "view_invoices"  # §4.17 invoices
# Parent-user-only (never granted through a family role):
CONFIRM_ARRIVAL = "confirm_arrival"
CONFIRM_COMPLETION = "confirm_completion"

FAMILY_PERMISSION_CODES = [
    VIEW_PARENT,
    EDIT_PARENT,
    INVITE_MEMBERS,
    REQUEST_SERVICES,
    VIEW_QUOTATIONS,
    APPROVE_QUOTATIONS,
    MAKE_PAYMENTS,
    VIEW_TASKS,
    MANAGE_PERMISSIONS,
    MANAGE_PARENT_ACCESS,
    CONFIRM_HOURS,
    VIEW_INVOICES,
]

OWNER, ADMINISTRATOR, REQUEST_MANAGER, VIEWER = (
    "owner",
    "administrator",
    "request_manager",
    "viewer",
)
ROLE_ORDER = [OWNER, ADMINISTRATOR, REQUEST_MANAGER, VIEWER]
ASSIGNABLE_BY_OWNER = [ADMINISTRATOR, REQUEST_MANAGER, VIEWER]
ASSIGNABLE_BY_OTHERS = [REQUEST_MANAGER, VIEWER]
_O, _A, _R, _V = (
    OWNER,
    ADMINISTRATOR,
    REQUEST_MANAGER,
    VIEWER,
)  # compact aliases for the table below only

# permission -> role -> default (True/False). "Configurable" in the SRS = False here.
ROLE_DEFAULTS: dict[str, dict[str, bool]] = {
    VIEW_PARENT: {_O: True, _A: True, _R: True, _V: True},
    EDIT_PARENT: {_O: True, _A: True, _R: False, _V: False},
    INVITE_MEMBERS: {_O: True, _A: True, _R: False, _V: False},
    REQUEST_SERVICES: {_O: True, _A: True, _R: True, _V: False},
    VIEW_QUOTATIONS: {_O: True, _A: True, _R: True, _V: True},
    APPROVE_QUOTATIONS: {_O: True, _A: True, _R: False, _V: False},
    MAKE_PAYMENTS: {_O: True, _A: False, _R: False, _V: False},
    VIEW_TASKS: {_O: True, _A: True, _R: True, _V: True},
    MANAGE_PERMISSIONS: {_O: True, _A: False, _R: False, _V: False},
    MANAGE_PARENT_ACCESS: {_O: True, _A: True, _R: False, _V: False},
    CONFIRM_HOURS: {_O: True, _A: True, _R: True, _V: False},
    VIEW_INVOICES: {_O: True, _A: True, _R: True, _V: False},
}


def role_defaults(role: str) -> set[str]:
    return {code for code, by_role in ROLE_DEFAULTS.items() if by_role.get(role)}


def membership_permissions(membership: FamilyMembership) -> set[str]:
    """Effective permission codes of one active membership."""
    if membership.status != FamilyMembership.Status.ACTIVE:
        return set()
    if membership.role == OWNER:
        return set(FAMILY_PERMISSION_CODES)
    codes = role_defaults(membership.role)
    for override in membership.permission_overrides.all():
        if override.permission_code not in FAMILY_PERMISSION_CODES:
            continue
        (codes.add if override.is_allowed else codes.discard)(override.permission_code)
    return codes


def active_membership(user, family_id):
    return (
        FamilyMembership.objects.filter(
            user=user, family_id=family_id, status=FamilyMembership.Status.ACTIVE
        )
        .prefetch_related("permission_overrides")
        .first()
    )


def family_permissions(user, family_id) -> set[str]:
    m = active_membership(user, family_id)
    return membership_permissions(m) if m else set()


def has_family_permission(user, family_id, code: str) -> bool:
    return code in family_permissions(user, family_id)
