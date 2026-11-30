import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.phone import normalize_phone
from apps.audit import services as audit
from apps.families import permissions as fp
from apps.families import usecases as family_uc
from apps.families.models import FamilyMembership, FamilyPermission
from apps.notifications import types as ntypes
from apps.notifications.services import notify
from apps.notifications.tasks import send_email_task, send_sms_task
from common.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    InvalidInputException,
    ObjectNotFoundException,
)

from .models import FamilyInvitation

Status = FamilyInvitation.Status


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _ttl():
    from apps.services.models import PlatformConfig

    return timedelta(
        hours=PlatformConfig.get().invitation_ttl_hours or settings.INVITATION_TTL_HOURS
    )


def link_for(token: str) -> str:
    return f"{settings.INVITATION_LINK_BASE}?token={token}"


def _deliver(invitation, token, inviter):
    link = link_for(token)
    family_name = invitation.family.name
    body = (
        f"{inviter.account.full_name} invited you to join the family '{family_name}' on "
        f"Mero Sahara.\n\nOpen this link to respond: {link}\n\n"
        f"The link expires on {invitation.expires_at:%Y-%m-%d %H:%M} UTC."
    )
    if invitation.invited_email:
        transaction.on_commit(
            lambda: send_email_task.delay(
                f"{inviter.account.full_name} invited you to Mero Sahara",
                body,
                invitation.invited_email,
            )
        )
    if invitation.invited_phone:
        transaction.on_commit(lambda: send_sms_task.delay(invitation.invited_phone, body))


def _check_role_and_overrides(inviter_membership, role, overrides):
    if role == fp.OWNER or role not in fp.ROLE_ORDER:
        raise InvalidInputException("Invalid role")
    allowed = (
        fp.ASSIGNABLE_BY_OWNER if inviter_membership.role == fp.OWNER else fp.ASSIGNABLE_BY_OTHERS
    )
    if role not in allowed:
        raise ForbiddenException("You cannot invite someone with this role")
    holds = fp.membership_permissions(inviter_membership)
    for code, value in (overrides or {}).items():
        if code not in fp.FAMILY_PERMISSION_CODES:
            raise InvalidInputException(f"Unknown permission: {code}")
        if not isinstance(value, bool):
            raise InvalidInputException(f"{code} must be true or false")
        if value and code not in holds:
            raise ForbiddenException(f"You cannot grant a permission you do not hold: {code}")


@transaction.atomic
def create_invitation(inviter, family_id, role, email="", phone="", overrides=None):
    m = family_uc.require_permission(inviter, family_id, fp.INVITE_MEMBERS)
    email = (email or "").strip().lower()
    phone = normalize_phone(phone) if phone else ""
    if not email and not phone:
        raise InvalidInputException("Provide an email address or a phone number")
    _check_role_and_overrides(m, role, overrides)
    if (
        email
        and FamilyMembership.objects.filter(
            family_id=family_id, status="active", user__email__iexact=email
        ).exists()
    ):
        raise ConflictException("This person is already a member of the family")
    token = secrets.token_urlsafe(32)
    try:
        with transaction.atomic():
            invitation = FamilyInvitation.objects.create(
                family_id=family_id,
                invited_email=email,
                invited_phone=phone,
                token_hash=_hash(token),
                invited_by=inviter,
                assigned_role=role,
                permission_overrides=overrides or {},
                expires_at=timezone.now() + _ttl(),
            )
    except IntegrityError:
        raise ConflictException("A pending invitation already exists for this email") from None
    audit.record(inviter, "invitation.created", invitation, new={"role": role, "email": email})
    _deliver(invitation, token, inviter)
    return invitation, token


def _locked(invitation_id=None, token=None):
    qs = FamilyInvitation.objects.select_for_update(of=("self",)).select_related("family")
    obj = (
        qs.filter(pk=invitation_id).first()
        if invitation_id
        else qs.filter(token_hash=_hash(token or "")).first()
    )
    if obj is None:
        raise ObjectNotFoundException("Invitation not found")
    return obj


def _expire_if_needed(invitation):
    if invitation.status == Status.PENDING and invitation.expires_at <= timezone.now():
        invitation.status = Status.EXPIRED
        invitation.save(update_fields=["status"])
    return invitation


def _belongs_to(user, invitation) -> bool:
    """The accepting user must prove they are the invitee through a *verified*
    channel — a stolen link alone is not enough."""
    acct = user.account
    if (
        invitation.invited_email
        and acct.is_email_verified
        and user.email.lower() == invitation.invited_email
    ):
        return True
    return bool(
        invitation.invited_phone
        and acct.is_phone_verified
        and acct.phone_number == invitation.invited_phone
    )


def preview(user, token):
    inv = _expire_if_needed(_locked_readonly(token))
    return inv


def _locked_readonly(token):
    obj = (
        FamilyInvitation.objects.select_related("family", "invited_by__account")
        .filter(token_hash=_hash(token or ""))
        .first()
    )
    if obj is None:
        raise ObjectNotFoundException("Invitation not found")
    return obj


@transaction.atomic
def accept_invitation(user, token):
    inv = _expire_if_needed(_locked(token=token))
    if inv.status != Status.PENDING:
        raise ConflictException(f"This invitation is {inv.status} and can no longer be accepted")
    if not _belongs_to(user, inv):
        raise ForbiddenException(
            "This invitation was sent to a different, or an unverified, email/phone number"
        )
    membership, created = FamilyMembership.objects.get_or_create(
        family=inv.family, user=user, defaults={"role": inv.assigned_role}
    )
    if not created:
        if membership.status == FamilyMembership.Status.ACTIVE:
            raise ConflictException("You are already a member of this family")
        membership.status = FamilyMembership.Status.ACTIVE
        membership.role = inv.assigned_role
        membership.removed_at = None
        membership.save(update_fields=["status", "role", "removed_at", "updated_at"])
        membership.permission_overrides.all().delete()
    for code, allowed in (inv.permission_overrides or {}).items():
        FamilyPermission.objects.update_or_create(
            membership=membership, permission_code=code, defaults={"is_allowed": allowed}
        )
    now = timezone.now()
    inv.status, inv.accepted_at, inv.responded_at, inv.accepted_by = Status.ACCEPTED, now, now, user
    inv.save(update_fields=["status", "accepted_at", "responded_at", "accepted_by"])
    audit.record(
        user, "invitation.accepted", inv, new={"family": inv.family_id, "role": inv.assigned_role}
    )
    notify(
        inv.invited_by,
        ntypes.INVITATION_ACCEPTED,
        "Invitation accepted",
        f"{user.account.full_name} joined '{inv.family.name}'.",
        related=inv.family,
    )
    return membership


@transaction.atomic
def reject_invitation(user, token):
    inv = _expire_if_needed(_locked(token=token))
    if inv.status != Status.PENDING:
        raise ConflictException(f"This invitation is {inv.status}")
    if not _belongs_to(user, inv):
        raise ForbiddenException("This invitation was sent to someone else")
    inv.status, inv.responded_at = Status.REJECTED, timezone.now()
    inv.save(update_fields=["status", "responded_at"])
    audit.record(user, "invitation.rejected", inv)
    return inv


@transaction.atomic
def revoke_invitation(actor, invitation_id):
    inv = _locked(invitation_id=invitation_id)
    family_uc.require_permission(actor, inv.family_id, fp.INVITE_MEMBERS)
    if inv.status != Status.PENDING:
        raise ConflictException(
            f"Only pending invitations can be revoked (this one is {inv.status})"
        )
    inv.status, inv.responded_at = Status.REVOKED, timezone.now()
    inv.save(update_fields=["status", "responded_at"])
    audit.record(actor, "invitation.revoked", inv)
    return inv


@transaction.atomic
def resend_invitation(actor, invitation_id):
    """Issue a fresh token and expiry. Works for pending and expired invitations;
    the old link stops working because the hash is replaced."""
    inv = _locked(invitation_id=invitation_id)
    family_uc.require_permission(actor, inv.family_id, fp.INVITE_MEMBERS)
    _expire_if_needed(inv)
    if inv.status not in (Status.PENDING, Status.EXPIRED):
        raise ConflictException(f"A {inv.status} invitation cannot be resent")
    if inv.send_count >= 5:
        raise BadRequestException("This invitation has been resent too many times")
    token = secrets.token_urlsafe(32)
    inv.token_hash, inv.status = _hash(token), Status.PENDING
    inv.expires_at, inv.send_count = timezone.now() + _ttl(), inv.send_count + 1
    try:
        inv.save(update_fields=["token_hash", "status", "expires_at", "send_count"])
    except IntegrityError:
        raise ConflictException("A pending invitation already exists for this email") from None
    audit.record(actor, "invitation.resent", inv)
    _deliver(inv, token, actor)
    return inv, token


def my_invitations(user):
    acct = user.account
    from django.db.models import Q

    q = Q()
    if acct.is_email_verified and user.email:
        q |= Q(invited_email=user.email.lower())
    if acct.is_phone_verified and acct.phone_number:
        q |= Q(invited_phone=acct.phone_number)
    if not q:
        return FamilyInvitation.objects.none()
    return FamilyInvitation.objects.filter(
        q, status=Status.PENDING, expires_at__gt=timezone.now()
    ).select_related("family", "invited_by__account")
