from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from common.exceptions import (
    ConflictException,
    ForbiddenException,
    InvalidInputException,
    ObjectNotFoundException,
)

from . import permissions as perms
from .models import Family, FamilyMembership, FamilyPermission


@transaction.atomic
def create_family(user, name: str) -> Family:
    family = Family.objects.create(name=name.strip(), owner=user)
    FamilyMembership.objects.create(family=family, user=user, role=perms.OWNER)
    audit.record(user, "family.created", family, new={"name": family.name})
    return family


def require_permission(user, family_id, code):
    """Raise 404 for non-members (do not reveal the family exists), 403 otherwise."""
    m = perms.active_membership(user, family_id)
    if m is None:
        raise ObjectNotFoundException("Family not found")
    if code not in perms.membership_permissions(m):
        raise ForbiddenException("You do not have permission to do this")
    return m


def get_membership_or_404(family_id, member_id) -> FamilyMembership:
    m = (
        FamilyMembership.objects.select_related("user__account")
        .filter(pk=member_id, family_id=family_id)
        .first()
    )
    if m is None:
        raise ObjectNotFoundException("Member not found")
    return m


def _validate_overrides(actor_codes: set[str], overrides: dict):
    for code, value in overrides.items():
        if code not in perms.FAMILY_PERMISSION_CODES:
            raise InvalidInputException(f"Unknown permission: {code}")
        if value is not None and not isinstance(value, bool):
            raise InvalidInputException(f"{code} must be true, false or null")
        if value and code not in actor_codes:
            raise ForbiddenException(f"You cannot grant a permission you do not hold: {code}")


@transaction.atomic
def update_member(actor, family_id, member_id, role=None, overrides=None):
    actor_m = require_permission(actor, family_id, perms.MANAGE_PERMISSIONS)
    actor_codes = perms.membership_permissions(actor_m)
    target = get_membership_or_404(family_id, member_id)
    if target.status != FamilyMembership.Status.ACTIVE:
        raise ObjectNotFoundException("Member not found")
    if target.role == perms.OWNER:
        raise ForbiddenException("The family owner's permissions cannot be changed")
    if target.pk == actor_m.pk:
        raise ForbiddenException("You cannot change your own permissions")
    # A non-owner may not alter an administrator (same-or-higher rank).
    if actor_m.role != perms.OWNER and target.role == perms.ADMINISTRATOR:
        raise ForbiddenException("Only the owner can change an administrator")

    before = {
        "role": target.role,
        "overrides": {o.permission_code: o.is_allowed for o in target.permission_overrides.all()},
    }
    if role is not None:
        allowed = (
            perms.ASSIGNABLE_BY_OWNER if actor_m.role == perms.OWNER else perms.ASSIGNABLE_BY_OTHERS
        )
        if role not in allowed:
            raise ForbiddenException("You cannot assign this role")
        target.role = role
        target.save(update_fields=["role", "updated_at"])
    if overrides:
        _validate_overrides(actor_codes, overrides)
        for code, value in overrides.items():
            if value is None:
                FamilyPermission.objects.filter(membership=target, permission_code=code).delete()
            else:
                FamilyPermission.objects.update_or_create(
                    membership=target, permission_code=code, defaults={"is_allowed": value}
                )
    target = (
        FamilyMembership.objects.prefetch_related("permission_overrides")
        .select_related("user__account")
        .get(pk=target.pk)
    )
    audit.record(
        actor,
        "family.member_permissions_changed",
        target,
        old=before,
        new={"role": target.role, "overrides": overrides or {}},
    )
    return target


@transaction.atomic
def remove_member(actor, family_id, member_id):
    target = get_membership_or_404(family_id, member_id)
    actor_m = perms.active_membership(actor, family_id)
    if actor_m is None:
        raise ObjectNotFoundException("Family not found")
    leaving = target.user_id == actor.pk
    if not leaving:
        if perms.MANAGE_PERMISSIONS not in perms.membership_permissions(actor_m):
            raise ForbiddenException("You do not have permission to remove members")
        if target.role == perms.ADMINISTRATOR and actor_m.role != perms.OWNER:
            raise ForbiddenException("Only the owner can remove an administrator")
    if target.role == perms.OWNER:
        raise ConflictException("The owner cannot be removed or leave the family")
    target.status = FamilyMembership.Status.REMOVED
    target.removed_at = timezone.now()
    target.save(update_fields=["status", "removed_at", "updated_at"])
    target.permission_overrides.all().delete()
    audit.record(actor, "family.member_removed", target, new={"user": target.user_id})
