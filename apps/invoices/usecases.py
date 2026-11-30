"""Customer billing (SRS §4.15, §4.17).

    service amount = approved hours × the platform rate agreed in the approved
                     quotation (snapshotted on the task)
    invoice total  = service amount + (disclosed additional charges)
                     + approved expenses + tax

Nothing here reads assistant compensation: the two money flows are independent.
"""

from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.audit import services as audit
from apps.expenses.models import Expense
from apps.notifications import types as ntypes
from apps.notifications.services import notify
from apps.services.models import PlatformConfig
from common.exceptions import ConflictException, ObjectNotFoundException
from common.utils.money import money

from .models import Invoice, InvoiceLineItem, InvoiceSequence


def _next_number() -> str:
    year = timezone.now().year
    InvoiceSequence.objects.get_or_create(year=year)
    seq = InvoiceSequence.objects.select_for_update(of=("self",)).get(year=year)
    seq.last_number += 1
    seq.save(update_fields=["last_number"])
    return f"MS-{year}-{seq.last_number:06d}"


def blockers(task) -> list[str]:
    """Why an invoice cannot be generated yet (empty list = ready)."""
    reasons = []
    approval = getattr(task, "hours_approval", None)
    if approval is None or approval.status != "approved":
        reasons.append("working hours are not approved")
    if task.status not in ("awaiting_completion_review", "completed"):
        reasons.append(f"task is {task.status}")
    if Expense.objects.filter(task=task, approval_status="pending").exists():
        reasons.append("some expenses are still pending review")
    return reasons


@transaction.atomic
def generate_for_task(task_id, actor=None) -> Invoice:
    from apps.tasks.usecases import lock_task

    task = lock_task(task_id)
    existing = Invoice.objects.filter(task=task).first()
    if existing:
        return existing
    reasons = blockers(task)
    if reasons:
        raise ConflictException("Cannot generate the invoice: " + "; ".join(reasons))
    cfg = PlatformConfig.get()
    approval = task.hours_approval
    hours, rate = approval.approved_hours, task.hourly_service_rate
    service_amount = money(hours * rate)
    q = task.quotation
    additional = money(q.additional_charges) if q else Decimal("0.00")
    expenses = list(Expense.objects.filter(task=task, approval_status="approved").order_by("id"))
    expense_total = sum((e.amount for e in expenses), Decimal("0.00"))
    taxable = service_amount + additional
    tax = money(taxable * cfg.tax_rate_percent / Decimal(100))
    total = service_amount + additional + expense_total + tax
    now = timezone.now()
    try:
        invoice = Invoice.objects.create(
            invoice_number=_next_number(),
            task=task,
            family=task.family,
            customer=task.family.owner,
            parent=task.parent,
            approved_hours=hours,
            hourly_service_rate=rate,
            service_amount=service_amount,
            additional_amount=additional,
            expense_amount=expense_total,
            tax_rate_percent=cfg.tax_rate_percent,
            tax_amount=tax,
            total_amount=total,
            currency=cfg.currency,
            quoted_total=q.estimated_total if q else None,
            exceeds_quotation=bool(q and total > q.estimated_total),
            issued_at=now,
            due_at=now + timedelta(days=cfg.invoice_due_days),
        )
    except IntegrityError:
        raise ConflictException("An invoice already exists for this task") from None
    items = [
        InvoiceLineItem(
            invoice=invoice,
            description=f"{task.service.name} — {hours} h × NPR {rate}",
            quantity=hours,
            unit_price=rate,
            amount=service_amount,
            item_type="service",
        )
    ]
    if additional:
        items.append(
            InvoiceLineItem(
                invoice=invoice,
                description=q.additional_charges_note or "Additional charge",
                quantity=1,
                unit_price=additional,
                amount=additional,
                item_type="additional_charge",
            )
        )
    items += [
        InvoiceLineItem(
            invoice=invoice,
            description=f"{e.category.name}: {e.description}",
            quantity=1,
            unit_price=e.amount,
            amount=e.amount,
            item_type="expense",
            expense=e,
        )
        for e in expenses
    ]
    InvoiceLineItem.objects.bulk_create(items)
    audit.record(
        actor,
        "invoice.generated",
        invoice,
        new={"number": invoice.invoice_number, "total": str(total)},
    )
    from apps.families import permissions as fp
    from apps.tasks.usecases import stakeholders

    for u in {invoice.customer, *stakeholders(task, codes=(fp.VIEW_INVOICES, fp.MAKE_PAYMENTS))}:
        notify(
            u,
            ntypes.INVOICE_GENERATED,
            "Invoice ready",
            f"{invoice.invoice_number}: NPR {total}, due {invoice.due_at:%Y-%m-%d}.",
            related=invoice,
            sms=True,
        )
    return invoice


def try_generate_for_task(task_id, actor=None):
    """Generate when ready, otherwise stay silent (called after every hours/expense decision)."""
    from apps.tasks.models import Task

    task = Task.objects.filter(pk=task_id).first()
    if task is None or Invoice.objects.filter(task_id=task_id).exists():
        return None
    if blockers(Task.objects.select_related("hours_approval").get(pk=task_id)):
        return None
    return generate_for_task(task_id, actor)


def recompute_status(invoice: Invoice) -> Invoice:
    """Derive paid/partial/pending from successful payments minus refunds.

    Caller holds the invoice row lock. Refund/dispute states are sticky and set
    by the payments use cases.
    """
    from apps.payments.models import Payment, Refund

    paid = Payment.objects.filter(invoice=invoice, status="succeeded").aggregate(s=Sum("amount"))[
        "s"
    ] or Decimal("0.00")
    refunded = Refund.objects.filter(payment__invoice=invoice, status="processed").aggregate(
        s=Sum("amount")
    )["s"] or Decimal("0.00")
    net = paid - refunded
    invoice.amount_paid = max(net, Decimal("0.00"))
    if invoice.status in (Invoice.Status.DISPUTED,):
        pass
    elif refunded > 0 and net <= 0:
        invoice.status = Invoice.Status.REFUNDED
    elif net >= invoice.total_amount:
        invoice.status = Invoice.Status.PAID
        invoice.paid_at = invoice.paid_at or timezone.now()
    elif net > 0:
        invoice.status = Invoice.Status.PARTIALLY_PAID
    elif Payment.objects.filter(invoice=invoice, status__in=["initiated", "pending"]).exists():
        invoice.status = Invoice.Status.PAYMENT_PENDING
    else:
        invoice.status = (
            Invoice.Status.OVERDUE if invoice.due_at < timezone.now() else Invoice.Status.GENERATED
        )
    if invoice.status != Invoice.Status.PAID:
        invoice.paid_at = None
    invoice.save()
    return invoice


def mark_overdue() -> int:
    qs = Invoice.objects.filter(
        status__in=["invoice_generated", "payment_pending", "partially_paid"],
        due_at__lt=timezone.now(),
    )
    return qs.update(status=Invoice.Status.OVERDUE)


def get_locked(invoice_id) -> Invoice:
    inv = Invoice.objects.select_for_update(of=("self",)).filter(pk=invoice_id).first()
    if inv is None:
        raise ObjectNotFoundException("Invoice not found")
    return inv
