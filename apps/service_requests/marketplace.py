"""Open job board: families price a request, matching assistants take it.

Flow (an alternative to the staff quotation path, which still works):

    family submits with a price ──► OPEN ──► an assistant accepts the offer ──► task (accepted)
                                      │
                                      └─► an assistant asks for more (≤ max_counter_offer_percent)
                                              └─► family accepts ──► task (accepted)

Taking a job writes an approved Quotation whose hourly rate is the agreed amount
spread over the expected duration, so the existing task, hours and invoice
machinery bill the agreed price (and pro-rata if the job runs longer or shorter).

Concurrency: every path locks the request row first, then the new task, then the
assistant — the same order as assignments — so two assistants racing for one
job serialise and the loser gets a clean 409.
"""

from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.assistants.models import Assistant, AssistantSkill
from apps.audit import services as audit
from apps.families import permissions as fp
from apps.notifications import types as ntypes
from apps.notifications.services import notify, notify_staff
from apps.parents.access import parent_permissions
from apps.parents.models import ParentUserAccess
from apps.services.models import PlatformConfig, ServiceRate
from common.exceptions import (
    ConflictException,
    ForbiddenException,
    InvalidInputException,
    ObjectNotFoundException,
)
from common.utils.money import money

from .models import Quotation, QuotationApproval, RequestOffer, ServiceRequest
from .usecases import S, _move, _specialist_hint, lock

OS = RequestOffer.Status


# ------------------------------------------------------------------ pricing
def suggested_amount(service, minutes) -> Decimal | None:
    """Catalog hourly rate × duration, or None when the service has no rate yet."""
    rate = ServiceRate.rate_for(service)
    if rate is None:
        return None
    return money(Decimal(rate) * Decimal(minutes) / Decimal(60))


def estimate(service, minutes) -> dict:
    cfg = PlatformConfig.get()
    minutes = max(minutes, service.minimum_duration_minutes)
    return {
        "service": service.pk,
        "expected_duration_minutes": minutes,
        "hourly_rate": ServiceRate.rate_for(service),
        "suggested_amount": suggested_amount(service, minutes),
        "tax_rate_percent": cfg.tax_rate_percent,
        "tax_label": cfg.tax_label,
        "max_counter_offer_percent": cfg.max_counter_offer_percent,
        "currency": cfg.currency,
    }


def max_counter(amount) -> Decimal:
    pct = PlatformConfig.get().max_counter_offer_percent
    return money(Decimal(amount) * (Decimal(100) + pct) / Decimal(100))


def validate_offer(amount):
    if amount is None or Decimal(amount) <= 0:
        raise InvalidInputException("The offered price must be more than zero")
    return money(amount)


# ------------------------------------------------------------------ matching
def _assistant_for(user) -> Assistant:
    a = Assistant.objects.select_related("user__account").filter(user=user).first()
    if a is None:
        raise ObjectNotFoundException("Assistant profile not found")
    return a


def _schedule(req):
    from apps.tasks.usecases import _schedule_for

    return _schedule_for(req)


def _skill_pool_exists(category_id) -> bool:
    return AssistantSkill.objects.filter(
        category_id=category_id, assistant__verification_status=Assistant.Verification.VERIFIED
    ).exists()


def matches(assistant: Assistant, req: ServiceRequest, *, skill_pool=None) -> bool:
    """Can this assistant see and take this open request?

    Hard rules: verified, not unavailable/suspended, no schedule clash.
    Matching: has the service's category skill (if any verified assistant has it —
    otherwise everyone verified qualifies) and, when areas have boundaries and
    the request has a pin, works in an area containing it.
    """
    from apps.assignments.usecases import BLOCKING_AVAILABILITY, assert_no_overlap

    if not assistant.is_verified or assistant.availability_status in BLOCKING_AVAILABILITY:
        return False
    if skill_pool is None:
        skill_pool = _skill_pool_exists(req.service.category_id)
    if skill_pool and not assistant.skills.filter(category_id=req.service.category_id).exists():
        return False
    if req.location is not None:
        bounded = [
            x for x in assistant.service_areas.all() if x.boundary is not None and x.is_active
        ]
        if bounded and not any(x.boundary.contains(req.location) for x in bounded):
            return False
    start, end = _schedule(req)
    try:
        assert_no_overlap(assistant, start, end)
    except ConflictException:
        return False
    return True


def open_requests_for(user):
    """Open requests this assistant may take, soonest first."""
    a = _assistant_for(user)
    if not a.is_verified:
        return a, []
    reqs = (
        ServiceRequest.objects.filter(status=S.OPEN)
        .select_related("service__category", "parent")
        .order_by("preferred_date", "preferred_time", "id")
    )
    pools: dict[int, bool] = {}
    out = []
    for r in reqs:
        cid = r.service.category_id
        if cid not in pools:
            pools[cid] = _skill_pool_exists(cid)
        if matches(a, r, skill_pool=pools[cid]):
            out.append(r)
    return a, out


def get_open_for(user, request_id) -> tuple[Assistant, ServiceRequest]:
    a = _assistant_for(user)
    req = (
        ServiceRequest.objects.select_related("service__category", "parent")
        .filter(pk=request_id)
        .first()
    )
    # A request the assistant may not take is "not found" for them (privacy).
    if req is None or req.status != S.OPEN or not matches(a, req):
        raise ObjectNotFoundException("This job is no longer available")
    return a, req


def _notify_matching_assistants(req):
    from apps.assignments.usecases import rank_assistants

    start, end = _schedule(req)
    pool = _skill_pool_exists(req.service.category_id)
    price = f"NPR {req.offered_amount}"
    for a, info in rank_assistants(req.service, start, end, req.location):
        if (pool and not info["skill_match"]) or info["area_match"] is False:
            continue
        notify(
            a.user,
            ntypes.REQUEST_SUBMITTED,
            "New job available",
            f"{req.service.name} on {req.preferred_date:%d %b} — {price}.",
            related=req,
        )


# ------------------------------------------------------------------ family side
def open_on_submit(user, req: ServiceRequest) -> bool:
    """Called from submit_request with the request locked. Puts a priced request
    on the board; returns False (staff quotation path) when there is no price."""
    if req.suggested_amount is None:
        req.suggested_amount = suggested_amount(req.service, req.expected_duration_minutes)
    if req.offered_amount is None:
        req.offered_amount = req.suggested_amount
    if req.offered_amount is None:
        return False
    _move(req, S.OPEN, user, f"open for assistants at NPR {req.offered_amount}")
    return True


def after_open(req):
    """Notifications once the OPEN transition is saved."""
    notify_staff(
        "manage_requests",
        ntypes.REQUEST_SUBMITTED,
        "New open job",
        f"{req.service.name} for {req.parent.full_name} at NPR {req.offered_amount}. "
        f"{_specialist_hint(req)}".strip(),
        related=req,
    )
    _notify_matching_assistants(req)


def _require_decider(user, req):
    perms = parent_permissions(user, req.parent_id)
    if fp.VIEW_PARENT not in perms:
        raise ObjectNotFoundException("Request not found")
    if fp.APPROVE_QUOTATIONS not in perms and fp.REQUEST_SERVICES not in perms:
        raise ForbiddenException("You do not have permission to change the price of this request")
    return perms


@transaction.atomic
def change_offer(user, request_id, amount):
    req = lock(request_id)
    _require_decider(user, req)
    if req.status != S.OPEN:
        raise ConflictException("The price can only change while the job is open")
    amount = validate_offer(amount)
    old = req.offered_amount
    req.offered_amount = amount
    req.save(update_fields=["offered_amount", "updated_at"])
    audit.record(
        user, "request.offer_changed", req, old={"amount": str(old)}, new={"amount": str(amount)}
    )
    # Counters the new price already covers are moot; the family can accept one anyway.
    return req


@transaction.atomic
def decide_offer(user, request_id, offer_id, accept: bool, reason=""):
    req = lock(request_id)
    perms = parent_permissions(user, req.parent_id)
    if fp.VIEW_PARENT not in perms:
        raise ObjectNotFoundException("Request not found")
    if fp.APPROVE_QUOTATIONS not in perms:
        raise ForbiddenException("You do not have permission to accept or decline prices")
    offer = (
        RequestOffer.objects.select_for_update(of=("self",))
        .select_related("assistant__user__account")
        .filter(pk=offer_id, request=req)
        .first()
    )
    if offer is None:
        raise ObjectNotFoundException("Offer not found")
    if offer.status != OS.PENDING:
        raise ConflictException(f"This offer is already {offer.status}")
    if req.status != S.OPEN:
        raise ConflictException("This job is no longer open")
    now = timezone.now()
    if not accept:
        offer.status, offer.decided_by, offer.decided_at = OS.DECLINED, user, now
        offer.save(update_fields=["status", "decided_by", "decided_at", "updated_at"])
        audit.record(user, "request.offer_declined", offer, new={"reason": reason})
        notify(
            offer.assistant.user,
            ntypes.QUOTATION_DECIDED,
            "Price not accepted",
            f"The family kept NPR {req.offered_amount} for {req.service.name}."
            + (f" {reason}" if reason else ""),
            related=req,
        )
        return req, None
    if not matches(offer.assistant, req):
        offer.status, offer.decided_at = OS.EXPIRED, now
        offer.save(update_fields=["status", "decided_at", "updated_at"])
        raise ConflictException("This assistant is no longer available for this job")
    offer.status, offer.decided_by, offer.decided_at = OS.ACCEPTED, user, now
    offer.save(update_fields=["status", "decided_by", "decided_at", "updated_at"])
    as_parent = ParentUserAccess.objects.filter(
        parent_id=req.parent_id, user=user, revoked_at__isnull=True
    ).exists()
    task = _award(
        req,
        offer.assistant,
        offer.amount,
        actor=user,
        decided_by=user,
        decided_as_parent=as_parent,
        note=f"{offer.assistant.user.account.full_name}'s price of NPR {offer.amount} accepted",
    )
    return req, task


# ------------------------------------------------------------------ assistant side
@transaction.atomic
def accept_open(user, request_id):
    req = lock(request_id)
    a = _assistant_for(user)
    if req.status != S.OPEN:
        raise ConflictException("Sorry, this job has already been taken or closed")
    if not matches(a, req):
        raise ConflictException("You cannot take this job (availability, skills or schedule)")
    return _award(
        req,
        a,
        req.offered_amount,
        actor=user,
        decided_by=req.requested_by,
        decided_as_parent=False,
        note=f"Taken by {a.user.account.full_name} at the offered NPR {req.offered_amount}",
    )


@transaction.atomic
def counter_offer(user, request_id, amount, note=""):
    req = lock(request_id)
    a = _assistant_for(user)
    if req.status != S.OPEN:
        raise ConflictException("Sorry, this job has already been taken or closed")
    if not matches(a, req):
        raise ConflictException("You cannot take this job (availability, skills or schedule)")
    amount = validate_offer(amount)
    cap = max_counter(req.offered_amount)
    if amount <= req.offered_amount:
        raise InvalidInputException(
            "To take the job at the offered price, accept it instead of asking for more"
        )
    if amount > cap:
        pct = PlatformConfig.get().max_counter_offer_percent
        raise InvalidInputException(f"You can ask for at most NPR {cap} ({pct}% above the offer)")
    RequestOffer.objects.filter(request=req, assistant=a, status=OS.PENDING).update(
        status=OS.WITHDRAWN, decided_at=timezone.now()
    )
    offer = RequestOffer.objects.create(request=req, assistant=a, amount=amount, note=note[:300])
    audit.record(user, "request.counter_offer", offer, new={"amount": str(amount)})
    _notify_family(
        req,
        "An assistant asked for a different price",
        f"{a.user.account.full_name} can do {req.service.name} for NPR {amount} "
        f"(you offered NPR {req.offered_amount}). Accept or decline in the app.",
    )
    return offer


@transaction.atomic
def withdraw_offer(user, request_id):
    req = lock(request_id)
    a = _assistant_for(user)
    n = RequestOffer.objects.filter(request=req, assistant=a, status=OS.PENDING).update(
        status=OS.WITHDRAWN, decided_at=timezone.now()
    )
    if not n:
        raise ConflictException("You have no pending price request for this job")
    return req


def my_pending_offer(assistant, req):
    return RequestOffer.objects.filter(request=req, assistant=assistant, status=OS.PENDING).first()


# ------------------------------------------------------------------ closing
def expire_pending(req, reason, notify_assistants=True):
    """The job closed (taken, cancelled, pulled into staff review): end open counters."""
    pending = list(
        RequestOffer.objects.select_related("assistant__user").filter(
            request=req, status=OS.PENDING
        )
    )
    RequestOffer.objects.filter(pk__in=[o.pk for o in pending]).update(
        status=OS.EXPIRED, decided_at=timezone.now()
    )
    if notify_assistants:
        for o in pending:
            notify(
                o.assistant.user,
                ntypes.GENERAL,
                "Job closed",
                f"{req.service.name} on {req.preferred_date:%d %b}: {reason}.",
                related=req,
            )


def _notify_family(req, title, message):
    from apps.families.models import FamilyMembership

    recipients = {}
    for m in FamilyMembership.objects.filter(
        family_id=req.family_id, status="active"
    ).select_related("user"):
        if fp.APPROVE_QUOTATIONS in fp.membership_permissions(m):
            recipients[m.user_id] = m.user
    recipients.setdefault(req.requested_by_id, req.requested_by)
    for u in recipients.values():
        notify(u, ntypes.QUOTATION_PREPARED, title, message, related=req)


def _award(req, assistant, amount, *, actor, decided_by, decided_as_parent, note):
    """Agree the price, create the task and hand it to the assistant (accepted)."""
    from apps.assignments.usecases import claim
    from apps.tasks.usecases import create_task_from_request

    amount = money(amount)
    cfg = PlatformConfig.get()
    hours = money(Decimal(req.expected_duration_minutes) / Decimal(60))
    rate = money(amount / hours)
    tax = money(amount * cfg.tax_rate_percent / Decimal(100))
    Quotation.objects.filter(request=req, status__in=Quotation.LIVE).update(
        status=Quotation.Status.SUPERSEDED
    )
    last = Quotation.objects.filter(request=req).order_by("-version").first()
    now = timezone.now()
    q = Quotation.objects.create(
        request=req,
        version=(last.version if last else 0) + 1,
        estimated_hours=hours,
        hourly_service_rate=rate,
        estimated_service_amount=amount,
        estimated_tax=tax,
        estimated_total=amount + tax,
        status=Quotation.Status.APPROVED,
        valid_until=now + timedelta(days=cfg.quotation_validity_days),
        notes="Agreed on the open job board",
        sent_at=now,
        approved_at=now,
    )
    QuotationApproval.objects.create(
        quotation=q,
        decided_by=decided_by,
        decided_as_parent=decided_as_parent,
        decision="approved",
        comments=note[:500],
        quotation_version=q.version,
        approved_amount=q.estimated_total,
    )
    req.agreed_amount = amount
    _move(req, S.APPROVED, actor, note)
    req.save()
    expire_pending(req, "it was taken by another assistant")
    task = create_task_from_request(actor, req.pk)
    claim(task.pk, assistant.pk, actor)
    audit.record(
        actor, "request.awarded", req, new={"assistant": assistant.pk, "amount": str(amount)}
    )
    name = assistant.user.account.full_name
    _notify_family(
        req,
        "Assistant confirmed",
        f"{name} will help with {req.service.name} on {req.preferred_date:%d %b} for NPR {amount}.",
    )
    notify(
        assistant.user,
        ntypes.ASSISTANT_ASSIGNED,
        "Job confirmed",
        f"{req.service.name} on {req.preferred_date:%d %b} for NPR {amount} is yours.",
        related=task,
    )
    notify_staff(
        "manage_tasks",
        ntypes.ASSIGNMENT_ACCEPTED,
        "Open job taken",
        f"{name} took {req.service.name} for {req.parent.full_name} at NPR {amount} (task {task.pk}).",
        related=task,
    )
    return task
