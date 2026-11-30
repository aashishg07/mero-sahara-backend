from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.families import permissions as fp
from apps.notifications import types as ntypes
from apps.notifications.services import notify, notify_staff
from apps.parents.access import parent_permissions, require_parent_permission
from apps.parents.models import ParentFamily, ParentUserAccess
from apps.services.models import PlatformConfig, Service, ServiceRate
from common.exceptions import (
    ConflictException,
    ForbiddenException,
    InvalidInputException,
    ObjectNotFoundException,
)
from common.utils.money import money

from .models import Quotation, QuotationApproval, RequestEvent, ServiceRequest

S = ServiceRequest.Status
QS = Quotation.Status

# Requester-driven and admin-driven transitions in one table, so an illegal jump
# is rejected in a single place (SRS §14: task transitions follow permitted
# state transitions — the same discipline applied to requests).
TRANSITIONS = {
    S.DRAFT: {S.SUBMITTED, S.OPEN, S.CANCELLED},
    S.SUBMITTED: {S.UNDER_REVIEW, S.CANCELLED, S.REJECTED},
    # Open job board: an assistant takes it (→ approved → converted), or staff pull
    # it into the quotation path (→ under_review).
    S.OPEN: {S.UNDER_REVIEW, S.APPROVED, S.CANCELLED, S.REJECTED},
    S.UNDER_REVIEW: {S.CLARIFICATION_REQUIRED, S.QUOTATION_PREPARED, S.REJECTED, S.CANCELLED},
    S.CLARIFICATION_REQUIRED: {S.SUBMITTED, S.OPEN, S.CANCELLED, S.REJECTED},
    S.QUOTATION_PREPARED: {
        S.AWAITING_APPROVAL,
        S.UNDER_REVIEW,
        S.QUOTATION_PREPARED,
        S.CANCELLED,
        S.REJECTED,
    },
    S.AWAITING_APPROVAL: {
        S.APPROVED,
        S.UNDER_REVIEW,
        S.QUOTATION_PREPARED,
        S.CANCELLED,
        S.REJECTED,
    },
    S.APPROVED: {S.CONVERTED, S.QUOTATION_PREPARED, S.CANCELLED},
    S.REJECTED: set(),
    S.CANCELLED: set(),
    S.CONVERTED: set(),
}


def _move(req: ServiceRequest, to, actor, note="") -> None:
    if to not in TRANSITIONS[S(req.status)]:
        raise ConflictException(f"A request that is {req.status} cannot become {to.value}")
    RequestEvent.objects.create(
        request=req, actor=actor, from_status=req.status, to_status=to.value, note=note[:500]
    )
    req.status, req.status_note = to, note[:500]


def _assert_future(day, time=None):
    """A request's date (and, for today, its time) must not be in the past."""
    from datetime import datetime

    from apps.tasks.usecases import KTM

    now = timezone.now().astimezone(KTM)
    if day < now.date():
        raise InvalidInputException("preferred_date cannot be in the past")
    if day == now.date():
        if time is None:
            raise InvalidInputException("Choose a time for a request made for today")
        if datetime.combine(day, time, tzinfo=KTM) <= now:
            raise InvalidInputException(
                f"Choose a time later than now ({now:%H:%M}) for a request made for today"
            )


def _close_offers(req, reason):
    from .marketplace import expire_pending

    expire_pending(req, reason)


def lock(request_id) -> ServiceRequest:
    req = (
        ServiceRequest.objects.select_for_update(of=("self",))
        .select_related("parent", "service", "family")
        .filter(pk=request_id)
        .first()
    )
    if req is None:
        raise ObjectNotFoundException("Request not found")
    return req


# ------------------------------------------------------------------ creating
def resolve_family(user, parent_id, family_id=None):
    """Pick the family a request is made under, validating the choice."""
    linked = {
        link.family_id for link in ParentFamily.objects.filter(parent_id=parent_id, status="active")
    }
    if family_id is not None:
        if family_id not in linked:
            raise InvalidInputException("This parent is not linked to that family")
        candidates = [family_id]
    else:
        candidates = list(linked)
    # Prefer a family the user belongs to; a parent-login user has none and
    # simply takes the parent's (single) family.
    from apps.families.models import FamilyMembership

    member_of = set(
        FamilyMembership.objects.filter(
            user=user, family_id__in=candidates, status="active"
        ).values_list("family_id", flat=True)
    )
    pool = [f for f in candidates if f in member_of] or (
        candidates
        if ParentUserAccess.objects.filter(
            parent_id=parent_id, user=user, revoked_at__isnull=True
        ).exists()
        else []
    )
    if len(pool) == 1:
        return pool[0]
    if not pool:
        raise ForbiddenException("No family available to make this request")
    raise InvalidInputException(
        "family_id is required: this parent belongs to several of your families"
    )


@transaction.atomic
def create_request(
    user, parent_id, service_id, family_id=None, submit=False, latitude=None, longitude=None, **data
):
    require_parent_permission(user, parent_id, fp.REQUEST_SERVICES)
    service = Service.objects.filter(
        pk=service_id, is_active=True, category__is_active=True
    ).first()
    if service is None:
        raise InvalidInputException("Service not found or not available")
    if data["expected_duration_minutes"] < service.minimum_duration_minutes:
        data["expected_duration_minutes"] = service.minimum_duration_minutes
    _assert_future(data["preferred_date"], data.get("preferred_time"))
    if data.get("offered_amount") is not None:
        from .marketplace import validate_offer

        data["offered_amount"] = validate_offer(data["offered_amount"])
    from django.contrib.gis.geos import Point

    req = ServiceRequest.objects.create(
        family_id=resolve_family(user, parent_id, family_id),
        parent_id=parent_id,
        requested_by=user,
        service=service,
        location=Point(longitude, latitude, srid=4326)
        if latitude is not None and longitude is not None
        else None,
        **data,
    )
    RequestEvent.objects.create(request=req, actor=user, to_status=S.DRAFT.value, note="created")
    audit.record(user, "request.created", req, new={"parent": parent_id, "service": service_id})
    if submit:
        submit_request(user, req.pk)
        req.refresh_from_db()
    return req


@transaction.atomic
def update_request(user, request_id, **data):
    req = lock(request_id)
    require_parent_permission(user, req.parent_id, fp.REQUEST_SERVICES)
    if req.status not in (S.DRAFT, S.CLARIFICATION_REQUIRED):
        raise ConflictException("Only draft requests, or ones needing clarification, can be edited")
    if "preferred_date" in data or "preferred_time" in data:
        _assert_future(
            data.get("preferred_date", req.preferred_date),
            data.get("preferred_time", req.preferred_time),
        )
    for k, v in data.items():
        setattr(req, k, v)
    req.save()
    audit.record(user, "request.updated", req, new=list(data))
    return req


@transaction.atomic
def submit_request(user, request_id):
    from . import marketplace

    req = lock(request_id)
    require_parent_permission(user, req.parent_id, fp.REQUEST_SERVICES)
    if req.status not in (S.DRAFT, S.CLARIFICATION_REQUIRED):
        raise ConflictException(f"A request that is {req.status} cannot be submitted")
    _assert_future(req.preferred_date, req.preferred_time)
    req.submitted_at = timezone.now()
    # Priced (by the family or the catalog rate) → open job board; else staff quote.
    if marketplace.open_on_submit(user, req):
        req.save()
        audit.record(user, "request.opened", req, new={"offered": str(req.offered_amount)})
        marketplace.after_open(req)
        return req
    _move(req, S.SUBMITTED, user, "submitted")
    req.save()
    audit.record(user, "request.submitted", req)
    notify_staff(
        "manage_requests",
        ntypes.REQUEST_SUBMITTED,
        "New service request",
        f"{req.service.name} for {req.parent.full_name}. {_specialist_hint(req)}".strip(),
        related=req,
    )
    return req


def _specialist_hint(req) -> str:
    """'Suggested: Asha (hospital visits), …' — routing by specialty, best effort."""
    try:
        from apps.assignments.usecases import rank_assistants
        from apps.tasks.usecases import _schedule_for

        start, end = _schedule_for(req)
        top = [
            (a, i)
            for a, i in rank_assistants(req.service, start, end, req.location)
            if i["specialty_match"]
        ][:3]
        if not top:
            return "No specialist match yet."
        return "Suggested: " + ", ".join(
            f"{a.user.account.full_name} ({', '.join(i['matched_tags'][:2])})" for a, i in top
        )
    except Exception:  # noqa: BLE001 - a hint must never block submitting a request
        return ""


@transaction.atomic
def cancel_request(user, request_id, reason=""):
    req = lock(request_id)
    perms = parent_permissions(user, req.parent_id)
    if req.requested_by_id != user.pk and fp.REQUEST_SERVICES not in perms:
        raise ForbiddenException("You cannot cancel this request")
    if fp.VIEW_PARENT not in perms:
        raise ObjectNotFoundException("Request not found")
    if hasattr(req, "task"):
        raise ConflictException("This request already has a task; cancel the task instead")
    _move(req, S.CANCELLED, user, reason or "cancelled")
    req.save()
    Quotation.objects.filter(request=req, status__in=Quotation.LIVE).update(status=QS.SUPERSEDED)
    _close_offers(req, "the family cancelled it")
    audit.record(user, "request.cancelled", req, new={"reason": reason})
    return req


# ------------------------------------------------------------------ admin review
@transaction.atomic
def start_review(admin, request_id):
    req = lock(request_id)
    _move(req, S.UNDER_REVIEW, admin, "review started")
    req.save()
    _close_offers(req, "our team is handling it directly")
    audit.record(admin, "request.review_started", req)
    return req


@transaction.atomic
def request_clarification(admin, request_id, message):
    if not message.strip():
        raise InvalidInputException("A message is required")
    req = lock(request_id)
    _move(req, S.CLARIFICATION_REQUIRED, admin, message)
    req.save()
    audit.record(admin, "request.clarification_requested", req, new={"message": message})
    notify(
        req.requested_by,
        ntypes.REQUEST_CLARIFICATION,
        "More information needed",
        message,
        related=req,
    )
    return req


@transaction.atomic
def reject_request(admin, request_id, reason):
    if not reason.strip():
        raise InvalidInputException("A reason is required")
    req = lock(request_id)
    _move(req, S.REJECTED, admin, reason)
    req.save()
    Quotation.objects.filter(request=req, status__in=Quotation.LIVE).update(status=QS.SUPERSEDED)
    _close_offers(req, "it was closed by our team")
    audit.record(admin, "request.rejected", req, new={"reason": reason})
    notify(req.requested_by, ntypes.QUOTATION_DECIDED, "Request not accepted", reason, related=req)
    return req


# ------------------------------------------------------------------ quotations
def compute_quotation(hours, rate, expenses, additional, tax_percent):
    hours, rate = Decimal(hours), Decimal(rate)
    service_amount = money(hours * rate)
    subtotal = service_amount + money(expenses) + money(additional)
    tax = money(subtotal * Decimal(tax_percent) / Decimal(100))
    return service_amount, tax, subtotal + tax


@transaction.atomic
def prepare_quotation(
    admin,
    request_id,
    *,
    estimated_hours,
    hourly_service_rate=None,
    estimated_expenses=0,
    additional_charges=0,
    additional_charges_note="",
    valid_days=None,
    conditions="",
    notes="",
    send=True,
    allow_rate_override=False,
):
    req = lock(request_id)
    if req.status in (S.SUBMITTED, S.OPEN):
        _move(req, S.UNDER_REVIEW, admin, "review started")
        _close_offers(req, "our team is handling it directly")
    if hasattr(req, "task"):
        raise ConflictException(
            "This request already has a task; its quotation can no longer change"
        )
    if S(req.status) not in (S.UNDER_REVIEW, S.QUOTATION_PREPARED, S.AWAITING_APPROVAL, S.APPROVED):
        raise ConflictException(f"Cannot quote a request that is {req.status}")
    if estimated_hours <= 0:
        raise InvalidInputException("estimated_hours must be positive")
    if min(estimated_expenses, additional_charges) < 0:
        raise InvalidInputException("Amounts cannot be negative")
    if additional_charges and not additional_charges_note.strip():
        raise InvalidInputException("Additional charges must be disclosed with a note")
    standard = ServiceRate.rate_for(req.service)
    rate = hourly_service_rate if hourly_service_rate is not None else standard
    if rate is None:
        raise ConflictException("This service has no hourly rate configured yet")
    if (
        hourly_service_rate is not None
        and standard != hourly_service_rate
        and not allow_rate_override
    ):
        raise ForbiddenException("Overriding the platform rate needs the manage_pricing permission")
    cfg = PlatformConfig.get()
    service_amount, tax, total = compute_quotation(
        estimated_hours, rate, estimated_expenses, additional_charges, cfg.tax_rate_percent
    )

    previous = (
        Quotation.objects.select_for_update(of=("self",))
        .filter(request=req)
        .order_by("-version")
        .first()
    )
    version = (previous.version if previous else 0) + 1
    Quotation.objects.filter(request=req, status__in=Quotation.LIVE).update(status=QS.SUPERSEDED)
    quotation = Quotation.objects.create(
        request=req,
        version=version,
        estimated_hours=estimated_hours,
        hourly_service_rate=rate,
        estimated_service_amount=service_amount,
        estimated_expenses=money(estimated_expenses),
        additional_charges=money(additional_charges),
        additional_charges_note=additional_charges_note,
        estimated_tax=tax,
        estimated_total=total,
        valid_until=timezone.now() + timedelta(days=valid_days or cfg.quotation_validity_days),
        conditions=conditions,
        notes=notes,
        prepared_by=admin,
    )
    _move(req, S.QUOTATION_PREPARED, admin, f"quotation v{version} prepared")
    req.save()
    audit.record(
        admin, "quotation.prepared", quotation, new={"version": version, "total": str(total)}
    )
    if send:
        send_quotation(admin, quotation.pk, _locked_req=req)
    return quotation


@transaction.atomic
def send_quotation(admin, quotation_id, _locked_req=None):
    q = Quotation.objects.select_for_update(of=("self",)).filter(pk=quotation_id).first()
    if q is None:
        raise ObjectNotFoundException("Quotation not found")
    req = _locked_req or lock(q.request_id)
    if q.status != QS.DRAFT:
        raise ConflictException("Only a draft quotation can be sent")
    _move(req, S.AWAITING_APPROVAL, admin, f"quotation v{q.version} sent")
    req.save()
    q.status, q.sent_at = QS.SENT, timezone.now()
    q.save(update_fields=["status", "sent_at", "updated_at"])
    audit.record(admin, "quotation.sent", q)
    _notify_approvers(req, q)
    return q


def _notify_approvers(req, q):
    from apps.families.models import FamilyMembership

    recipients = {}
    for m in FamilyMembership.objects.filter(
        family_id=req.family_id, status="active"
    ).select_related("user"):
        if fp.VIEW_QUOTATIONS in fp.membership_permissions(m):
            recipients[m.user_id] = m.user
    for access in ParentUserAccess.objects.filter(
        parent_id=req.parent_id, revoked_at__isnull=True
    ).select_related("user"):
        recipients[access.user_id] = access.user
    for user in recipients.values():
        notify(
            user,
            ntypes.QUOTATION_PREPARED,
            "Quotation ready",
            f"NPR {q.estimated_total} for {req.service.name}. Valid until {q.valid_until:%Y-%m-%d}.",
            related=req,
        )


def _expire_if_stale(request_id) -> bool:
    """Commit the expiry of an out-of-date SENT quotation, in its own
    transaction so it survives the refusal that follows."""
    with transaction.atomic():
        req = lock(request_id)
        q = (
            Quotation.objects.select_for_update(of=("self",))
            .filter(request=req, status=QS.SENT)
            .first()
        )
        if q is None or q.valid_until > timezone.now():
            return False
        q.status = QS.EXPIRED
        q.save(update_fields=["status", "updated_at"])
        if req.status == S.AWAITING_APPROVAL:
            _move(req, S.UNDER_REVIEW, None, "quotation expired")
            req.save()
        return True


def approve_quotation(user, request_id, comments=""):
    return _decide(user, request_id, "approved", comments)


def reject_quotation(user, request_id, reason):
    if not reason.strip():
        raise InvalidInputException("A reason is required")
    return _decide(user, request_id, "rejected", reason)


def _decide(user, request_id, decision, comments):
    """Approve or reject the quotation currently awaiting a decision.

    Row-locks the request and quotation, so two family members approving at the
    same moment produce exactly one approval (the second sees APPROVED and gets
    a 409).
    """
    perms = parent_permissions(
        user,
        ServiceRequest.objects.values_list("parent_id", flat=True).filter(pk=request_id).first()
        or 0,
    )
    if fp.VIEW_PARENT not in perms:
        raise ObjectNotFoundException("Request not found")
    if fp.APPROVE_QUOTATIONS not in perms:
        raise ForbiddenException("You do not have permission to approve or reject quotations")
    if _expire_if_stale(request_id):
        raise ConflictException("This quotation has expired; ask for a new one")
    with transaction.atomic():
        req = lock(request_id)
        q = (
            Quotation.objects.select_for_update(of=("self",))
            .filter(request=req, status=QS.SENT)
            .first()
        )
        if q is None or req.status != S.AWAITING_APPROVAL:
            raise ConflictException("There is no quotation waiting for a decision")
        as_parent = ParentUserAccess.objects.filter(
            parent_id=req.parent_id, user=user, revoked_at__isnull=True
        ).exists()
        QuotationApproval.objects.create(
            quotation=q,
            decided_by=user,
            decided_as_parent=as_parent,
            decision=decision,
            comments=comments,
            quotation_version=q.version,
            approved_amount=q.estimated_total if decision == "approved" else None,
        )
        if decision == "approved":
            q.status, q.approved_at = QS.APPROVED, timezone.now()
            _move(req, S.APPROVED, user, f"quotation v{q.version} approved")
        else:
            q.status = QS.REJECTED
            _move(req, S.UNDER_REVIEW, user, f"quotation v{q.version} rejected: {comments}")
        q.save(update_fields=["status", "approved_at", "updated_at"])
        req.save()
        audit.record(
            user,
            f"quotation.{decision}",
            q,
            new={"amount": str(q.estimated_total), "comments": comments},
        )
        notify_staff(
            "manage_requests",
            ntypes.QUOTATION_DECIDED,
            f"Quotation {decision}",
            f"{req.service.name} for {req.parent.full_name}: {comments or decision}",
            related=req,
        )
        return req, q


def expire_stale_quotations() -> int:
    """Periodic job: SENT quotations past valid_until become EXPIRED and their
    request goes back to review."""
    now, n = timezone.now(), 0
    for q in Quotation.objects.filter(status=QS.SENT, valid_until__lte=now).select_related(
        "request"
    ):
        with transaction.atomic():
            req = lock(q.request_id)
            q = Quotation.objects.select_for_update(of=("self",)).get(pk=q.pk)
            if q.status != QS.SENT:
                continue
            q.status = QS.EXPIRED
            q.save(update_fields=["status", "updated_at"])
            if req.status == S.AWAITING_APPROVAL:
                _move(req, S.UNDER_REVIEW, None, "quotation expired")
                req.save()
            n += 1
    return n
