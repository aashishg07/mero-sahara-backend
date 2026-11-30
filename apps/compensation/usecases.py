from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.assistants.models import AssistantRate
from apps.audit import services as audit
from apps.notifications import types as ntypes
from apps.notifications.services import notify
from common.exceptions import (
    ConflictException,
    InvalidInputException,
    ObjectNotFoundException,
)
from common.utils.money import money

from .models import AssistantPayout, Compensation, CompensationAdjustment

C = Compensation.Status


def create_for_approved_hours(task, approval, admin) -> Compensation:
    """Called inside the hours-approval transaction. Idempotent by construction:
    `task` is OneToOne, so a duplicate approval can never create a second row."""
    assistant = task.assistant
    if assistant is None:
        raise ConflictException("The task has no assistant to compensate")
    at = task.actual_start or timezone.now()
    rate = AssistantRate.rate_for(assistant, at)
    if rate is None:
        raise ConflictException(
            "No compensation rate is configured for this assistant. Set one under Assistants → Rates, then approve again."
        )
    now = timezone.now()
    try:
        with transaction.atomic():
            comp = Compensation.objects.create(
                task=task,
                assistant=assistant,
                approved_hours=approval.approved_hours,
                hourly_rate=rate,
                total_amount=money(approval.approved_hours * rate),
                status=C.PAYABLE,
                approved_by=admin,
                approved_at=now,
                payable_at=now,
            )
    except IntegrityError:
        raise ConflictException("Compensation already exists for this task") from None
    audit.record(
        admin,
        "compensation.payable",
        comp,
        new={
            "hours": str(comp.approved_hours),
            "rate": str(rate),
            "amount": str(comp.total_amount),
        },
    )
    notify(
        assistant.user,
        ntypes.COMPENSATION_PAYABLE,
        "Earnings ready",
        f"NPR {comp.total_amount} for task {task.pk} is now payable.",
        related=comp,
        sms=True,
    )
    return comp


def adjust_for_hours_change(task, previous_hours, new_hours, reason, admin):
    comp = Compensation.objects.select_for_update(of=("self",)).filter(task=task).first()
    if comp is None:
        return None
    delta = money((new_hours - previous_hours) * comp.hourly_rate)
    adj = CompensationAdjustment.objects.create(
        compensation=comp,
        previous_hours=previous_hours,
        new_hours=new_hours,
        delta_amount=delta,
        reason=reason[:500],
        created_by=admin,
    )
    comp.approved_hours = new_hours
    comp.save(update_fields=["approved_hours", "updated_at"])
    _refresh_status(comp)
    audit.record(admin, "compensation.adjusted", comp, new={"delta": str(delta), "reason": reason})
    return adj


def _refresh_status(comp: Compensation):
    paid = comp.paid_amount
    effective = comp.effective_amount
    if comp.status == C.DISPUTED:
        return
    if paid <= 0:
        new = C.PAYABLE
    elif paid >= effective:
        new = C.PAID
    else:
        new = C.PARTIALLY_PAID
    if new != comp.status:
        comp.status = new
        comp.save(update_fields=["status", "updated_at"])


@transaction.atomic
def record_payout(
    admin, compensation_id, amount, payment_method, transaction_reference="", notes=""
) -> AssistantPayout:
    comp = (
        Compensation.objects.select_for_update(of=("self",))
        .select_related("assistant__user")
        .filter(pk=compensation_id)
        .first()
    )
    if comp is None:
        raise ObjectNotFoundException("Compensation not found")
    if comp.status in (C.PENDING_APPROVAL, C.DISPUTED):
        raise ConflictException(f"Compensation that is {comp.status} cannot be paid out")
    amount = money(amount)
    if amount <= 0:
        raise InvalidInputException("Amount must be positive")
    if not payment_method.strip():
        raise InvalidInputException("payment_method is required")
    if comp.reserved_amount + amount > comp.effective_amount:
        raise ConflictException(
            f"Payout exceeds what is owed (outstanding NPR {comp.effective_amount - comp.reserved_amount})"
        )
    try:
        payout = AssistantPayout.objects.create(
            assistant=comp.assistant,
            compensation=comp,
            amount=amount,
            payment_method=payment_method.strip(),
            transaction_reference=transaction_reference.strip(),
            processed_by=admin,
            notes=notes[:500],
        )
    except IntegrityError:
        raise ConflictException("This transaction reference was already used") from None
    audit.record(
        admin, "payout.recorded", payout, new={"amount": str(amount), "compensation": comp.pk}
    )
    return payout


@transaction.atomic
def mark_paid(admin, payout_id, transaction_reference=""):
    payout = AssistantPayout.objects.select_for_update(of=("self",)).filter(pk=payout_id).first()
    if payout is None:
        raise ObjectNotFoundException("Payout not found")
    comp = (
        Compensation.objects.select_for_update(of=("self",))
        .select_related("assistant__user")
        .get(pk=payout.compensation_id)
    )
    if payout.payout_status != AssistantPayout.Status.PENDING:
        raise ConflictException(f"This payout is already {payout.payout_status}")
    if transaction_reference.strip():
        payout.transaction_reference = transaction_reference.strip()
    if not payout.transaction_reference:
        raise InvalidInputException("A transaction reference is required to mark a payout paid")
    payout.payout_status, payout.paid_at, payout.processed_by = (
        AssistantPayout.Status.PAID,
        timezone.now(),
        admin,
    )
    try:
        payout.save()
    except IntegrityError:
        raise ConflictException("This transaction reference was already used") from None
    _refresh_status(comp)
    audit.record(
        admin,
        "payout.paid",
        payout,
        new={"amount": str(payout.amount), "ref": payout.transaction_reference},
    )
    notify(
        comp.assistant.user,
        ntypes.PAYOUT_PROCESSED,
        "Payout sent",
        f"NPR {payout.amount} was paid out.",
        related=payout,
        sms=True,
    )
    return payout


@transaction.atomic
def cancel_payout(admin, payout_id, status="cancelled", notes=""):
    if status not in ("cancelled", "failed"):
        raise InvalidInputException("status must be cancelled or failed")
    payout = AssistantPayout.objects.select_for_update(of=("self",)).filter(pk=payout_id).first()
    if payout is None:
        raise ObjectNotFoundException("Payout not found")
    if payout.payout_status != AssistantPayout.Status.PENDING:
        raise ConflictException("Only pending payouts can be cancelled")
    payout.payout_status, payout.notes = status, notes[:500]
    payout.save(update_fields=["payout_status", "notes", "updated_at"])
    audit.record(admin, f"payout.{status}", payout)
    return payout


def earnings_summary(assistant) -> dict:
    from django.db.models import Sum

    comps = Compensation.objects.filter(assistant=assistant)
    total = sum((c.effective_amount for c in comps), Decimal("0.00"))
    paid = AssistantPayout.objects.filter(assistant=assistant, payout_status="paid").aggregate(
        s=Sum("amount")
    )["s"] or Decimal("0.00")
    pending = AssistantPayout.objects.filter(
        assistant=assistant, payout_status="pending"
    ).aggregate(s=Sum("amount"))["s"] or Decimal("0.00")
    return {
        "total_earned": str(total),
        "total_paid": str(paid),
        "payout_in_progress": str(pending),
        "outstanding": str(total - paid),
        "currency": "NPR",
    }
