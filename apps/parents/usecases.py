from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import AccountProfile
from apps.accounts.phone import normalize_phone
from apps.accounts.usecases import send_otp
from apps.audit import services as audit
from apps.families import permissions as fp
from apps.families import usecases as family_uc
from apps.notifications import types as ntypes
from apps.notifications.services import notify
from common.exceptions import ConflictException, InvalidInputException, ObjectNotFoundException

from .access import require_parent_permission
from .models import EmergencyContact, Parent, ParentFamily, ParentUserAccess

User = get_user_model()

PARENT_FIELDS = (
    "full_name",
    "date_of_birth",
    "gender",
    "phone_number",
    "email",
    "address",
    "preferred_language",
    "accessibility_needs",
    "assistance_notes",
)


def _point(lat, lng):
    if lat is None or lng is None:
        return None
    if not (-90 <= float(lat) <= 90 and -180 <= float(lng) <= 180):
        raise InvalidInputException("Invalid coordinates")
    return Point(float(lng), float(lat), srid=4326)


@transaction.atomic
def register_parent(
    user, family_id, relationship="", latitude=None, longitude=None, **data
) -> Parent:
    family_uc.require_permission(user, family_id, fp.EDIT_PARENT)
    parent = Parent.objects.create(
        created_by=user,
        location=_point(latitude, longitude),
        **{k: v for k, v in data.items() if k in PARENT_FIELDS or k == "profile_photo"},
    )
    ParentFamily.objects.create(parent=parent, family_id=family_id, relationship=relationship)
    audit.record(user, "parent.registered", parent, new={"family": family_id})
    return parent


@transaction.atomic
def update_parent(user, parent_id, latitude=None, longitude=None, clear_location=False, **data):
    parent = require_parent_permission(user, parent_id, fp.EDIT_PARENT)
    old = {k: str(getattr(parent, k)) for k in PARENT_FIELDS}
    for key, value in data.items():
        if key in PARENT_FIELDS or key == "profile_photo":
            setattr(parent, key, value)
    if clear_location:
        parent.location = None
    elif latitude is not None and longitude is not None:
        parent.location = _point(latitude, longitude)
    parent.save()
    audit.record(
        user,
        "parent.updated",
        parent,
        old=old,
        new={k: str(getattr(parent, k)) for k in PARENT_FIELDS},
    )
    return parent


@transaction.atomic
def link_parent_to_family(user, parent_id, family_id, relationship=""):
    require_parent_permission(user, parent_id, fp.MANAGE_PARENT_ACCESS)
    family_uc.require_permission(user, family_id, fp.EDIT_PARENT)
    link, created = ParentFamily.objects.get_or_create(
        parent_id=parent_id,
        family_id=family_id,
        defaults={"relationship": relationship},
    )
    if not created and link.status != ParentFamily.Status.ACTIVE:
        link.status = ParentFamily.Status.ACTIVE
        link.save(update_fields=["status", "updated_at"])
    elif not created:
        raise ConflictException("Parent is already linked to this family")
    audit.record(user, "parent.family_linked", link, new={"family": family_id})
    return link


@transaction.atomic
def grant_parent_access(
    actor, parent_id, phone_number, flags: dict, full_name=""
) -> ParentUserAccess:
    """Give the parent their own login.

    If no account holds this phone, a parent-type account is created without a
    usable password; the parent activates it with an OTP sent to that phone
    (SRS §4.1 "parent account activation and linking").
    """
    parent = require_parent_permission(actor, parent_id, fp.MANAGE_PARENT_ACCESS)
    phone = normalize_phone(phone_number)
    profile = AccountProfile.objects.select_related("user").filter(phone_number=phone).first()
    if profile is None:
        user = User.objects.create_user(username=f"parent-{phone.lstrip('+')}", email="")
        user.set_unusable_password()
        user.save(update_fields=["password"])
        profile = AccountProfile.objects.create(
            user=user,
            user_type=AccountProfile.UserType.PARENT,
            full_name=full_name or parent.full_name,
            phone_number=phone,
            preferred_language=parent.preferred_language
            if parent.preferred_language in ("en", "ne")
            else "ne",
        )
    elif profile.user_type != AccountProfile.UserType.PARENT:
        raise ConflictException("This phone number belongs to a non-parent account")
    if ParentUserAccess.objects.filter(
        parent=parent, user=profile.user, revoked_at__isnull=True
    ).exists():
        raise ConflictException("This person already has access to this parent")
    access = ParentUserAccess.objects.create(
        parent=parent, user=profile.user, granted_by=actor, **flags
    )
    audit.record(actor, "parent.access_granted", access, new={"user": profile.user_id, **flags})
    if not profile.is_phone_verified:
        # Prompts the parent to log in with an OTP the first time.
        try:
            send_otp(phone, "login")
        except Exception:  # noqa: BLE001 - cooldown etc. must not block granting
            pass
    notify(
        profile.user,
        ntypes.GENERAL,
        "Mero Sahara access",
        f"{actor.account.full_name} gave you access to Mero Sahara.",
        related=access,
    )
    return access


@transaction.atomic
def update_parent_access(actor, parent_id, access_id, flags: dict) -> ParentUserAccess:
    require_parent_permission(actor, parent_id, fp.MANAGE_PARENT_ACCESS)
    access = (
        ParentUserAccess.objects.select_for_update(of=("self",))
        .filter(pk=access_id, parent_id=parent_id, revoked_at__isnull=True)
        .first()
    )
    if access is None:
        raise ObjectNotFoundException("Access not found")
    old = {k: getattr(access, k) for k in flags}
    for k, v in flags.items():
        setattr(access, k, v)
    access.save()
    audit.record(actor, "parent.access_updated", access, old=old, new=flags)
    return access


@transaction.atomic
def revoke_parent_access(actor, parent_id, access_id):
    require_parent_permission(actor, parent_id, fp.MANAGE_PARENT_ACCESS)
    access = (
        ParentUserAccess.objects.select_for_update(of=("self",))
        .filter(pk=access_id, parent_id=parent_id, revoked_at__isnull=True)
        .first()
    )
    if access is None:
        raise ObjectNotFoundException("Access not found")
    access.revoked_at = timezone.now()
    access.save(update_fields=["revoked_at", "updated_at"])
    audit.record(actor, "parent.access_revoked", access)


@transaction.atomic
def add_emergency_contact(user, parent_id, **data):
    require_parent_permission(user, parent_id, fp.EDIT_PARENT)
    try:
        return EmergencyContact.objects.create(parent_id=parent_id, **data)
    except IntegrityError:
        raise ConflictException("Could not add contact") from None
