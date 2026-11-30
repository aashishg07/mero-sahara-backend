from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.notifications import types as ntypes
from apps.notifications.services import notify, notify_staff
from common.exceptions import (
    ConflictException,
    ForbiddenException,
    InvalidInputException,
    ObjectNotFoundException,
)

from .models import Assistant, AssistantDocument, VerificationEvent

V = Assistant.Verification
A = Assistant.Availability

ADMIN_TRANSITIONS = {
    V.SUBMITTED: {V.UNDER_REVIEW, V.ADDITIONAL_INFO, V.VERIFIED, V.REJECTED},
    V.UNDER_REVIEW: {V.ADDITIONAL_INFO, V.VERIFIED, V.REJECTED},
    V.ADDITIONAL_INFO: {V.REJECTED},
    V.REJECTED: {V.UNDER_REVIEW},
    V.VERIFIED: {V.SUSPENDED, V.DEACTIVATED},
    V.SUSPENDED: {V.VERIFIED, V.DEACTIVATED},
    V.DRAFT: {V.DEACTIVATED},
    V.DEACTIVATED: set(),
}
NEEDS_NOTE = {V.REJECTED, V.ADDITIONAL_INFO, V.SUSPENDED, V.DEACTIVATED}


def get_for_user(user) -> Assistant:
    a = Assistant.objects.filter(user=user).first()
    if a is None:
        raise ObjectNotFoundException("Assistant profile not found")
    return a


@transaction.atomic
def register_assistant_profile(user) -> Assistant:
    if user.account.user_type != "assistant":
        raise ForbiddenException("Only assistant accounts can create an assistant profile")
    a, _ = Assistant.objects.get_or_create(user=user)
    return a


def _log(assistant, old, new, actor, note=""):
    VerificationEvent.objects.create(
        assistant=assistant, from_status=old, to_status=new, actor=actor, note=note[:500]
    )


def readiness_problems(a: Assistant) -> list[str]:
    problems = []
    if not (a.qualifications or "").strip():
        problems.append("qualifications")
    if not (a.specialties or "").strip():
        problems.append("at least one specialty tag")
    if not a.profile_photo:
        problems.append("profile photo")
    if not a.address:
        problems.append("address")
    if not a.emergency_contact_phone:
        problems.append("emergency contact")
    if not a.service_areas.exists():
        problems.append("at least one service area")
    if not a.skills.exists():
        problems.append("at least one skill")
    if not a.documents.filter(document_type__in=AssistantDocument.IDENTITY_TYPES).exists():
        problems.append("an identity document")
    return problems


@transaction.atomic
def submit_for_verification(user) -> Assistant:
    a = Assistant.objects.select_for_update(of=("self",)).filter(user=user).first()
    if a is None:
        raise ObjectNotFoundException("Assistant profile not found")
    if a.verification_status not in (V.DRAFT, V.ADDITIONAL_INFO):
        raise ConflictException(f"A {a.verification_status} application cannot be submitted")
    problems = readiness_problems(a)
    if problems:
        raise InvalidInputException("Profile incomplete. Missing: " + ", ".join(problems))
    old = a.verification_status
    a.verification_status, a.submitted_at = V.SUBMITTED, timezone.now()
    a.save(update_fields=["verification_status", "submitted_at", "updated_at"])
    _log(a, old, V.SUBMITTED, user)
    audit.record(user, "assistant.submitted", a)
    notify_staff(
        "manage_assistants",
        ntypes.GENERAL,
        "Assistant awaiting verification",
        f"{user.account.full_name} submitted an application.",
        related=a,
    )
    return a


@transaction.atomic
def decide_verification(admin, assistant_id, decision, note="") -> Assistant:
    a = Assistant.objects.select_for_update(of=("self",)).filter(pk=assistant_id).first()
    if a is None:
        raise ObjectNotFoundException("Assistant not found")
    try:
        target = V(decision)
    except ValueError:
        raise InvalidInputException("Unknown decision") from None
    old = V(a.verification_status)
    if target not in ADMIN_TRANSITIONS.get(old, set()):
        raise ConflictException(f"Cannot move an assistant from {old.value} to {target.value}")
    if target in NEEDS_NOTE and not note.strip():
        raise InvalidInputException("A note/reason is required for this decision")
    if target == V.VERIFIED and old != V.SUSPENDED:
        docs = a.documents.all()
        if docs.filter(verification_status=AssistantDocument.Status.PENDING).exists():
            raise ConflictException("Review all submitted documents first")
        if not docs.filter(
            document_type__in=AssistantDocument.IDENTITY_TYPES,
            verification_status=AssistantDocument.Status.APPROVED,
        ).exists():
            raise ConflictException("At least one identity document must be approved")
    a.verification_status, a.status_note = target, note[:500]
    if target == V.VERIFIED:
        a.verified_at, a.verified_by = timezone.now(), admin
        if old == V.SUSPENDED:
            a.availability_status = A.UNAVAILABLE
    if target in (V.SUSPENDED, V.DEACTIVATED, V.REJECTED):
        a.availability_status = A.SUSPENDED
    a.save()
    _log(a, old, target, admin, note)
    audit.record(
        admin,
        "assistant.verification",
        a,
        old={"status": old},
        new={"status": target, "note": note},
    )
    notify(
        a.user,
        ntypes.VERIFICATION_DECISION,
        "Verification update",
        f"Your verification status is now: {target.label}." + (f" {note}" if note else ""),
        related=a,
        sms=True,
    )
    return a


@transaction.atomic
def review_document(admin, assistant_id, doc_id, status, reason="") -> AssistantDocument:
    doc = (
        AssistantDocument.objects.select_for_update(of=("self",))
        .filter(pk=doc_id, assistant_id=assistant_id)
        .first()
    )
    if doc is None:
        raise ObjectNotFoundException("Document not found")
    if status not in ("approved", "rejected"):
        raise InvalidInputException("status must be approved or rejected")
    if status == "rejected" and not reason.strip():
        raise InvalidInputException("A rejection reason is required")
    doc.verification_status, doc.reviewed_by, doc.reviewed_at = status, admin, timezone.now()
    doc.rejection_reason = reason[:500] if status == "rejected" else ""
    doc.save()
    audit.record(
        admin,
        f"assistant.document_{status}",
        doc,
        new={"type": doc.document_type, "reason": reason},
    )
    return doc


SETTABLE_AVAILABILITY = {A.AVAILABLE, A.BUSY, A.ON_BREAK, A.UNAVAILABLE}


@transaction.atomic
def set_availability(user, status) -> Assistant:
    a = Assistant.objects.select_for_update(of=("self",)).filter(user=user).first()
    if a is None:
        raise ObjectNotFoundException("Assistant profile not found")
    try:
        target = A(status)
    except ValueError:
        raise InvalidInputException("Unknown availability status") from None
    if target not in SETTABLE_AVAILABILITY:
        raise InvalidInputException("This status is set by the system")
    if not a.is_verified:
        raise ForbiddenException("Only verified assistants can change availability")
    a.availability_status = target
    a.save(update_fields=["availability_status", "updated_at"])
    return a


def sync_assigned_status(assistant_id):
    """Keep `availability_status` honest when work starts/ends (called by tasks)."""
    from apps.tasks.models import Task

    busy = Task.objects.filter(assistant_id=assistant_id, status__in=Task.ACTIVE_STATUSES).exists()
    Assistant.objects.filter(pk=assistant_id, verification_status=V.VERIFIED).exclude(
        availability_status__in=[A.SUSPENDED]
    ).update(availability_status=A.ASSIGNED if busy else A.AVAILABLE)
