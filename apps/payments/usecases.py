import secrets
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.audit import services as audit
from apps.families import permissions as fp
from apps.invoices import usecases as invoice_uc
from apps.invoices.models import Invoice
from apps.notifications import types as ntypes
from apps.notifications.services import notify, notify_staff
from apps.parents.access import parent_permissions
from common.exceptions import (
    ConflictException,
    ForbiddenException,
    InvalidInputException,
    ObjectNotFoundException,
)
from common.utils.money import money

from .models import Payment, PaymentWebhookEvent, Refund
from .providers import get_provider

P = Payment.Status


def _require_payer(user, invoice):
    perms = parent_permissions(user, invoice.parent_id)
    if fp.VIEW_INVOICES not in perms and fp.MAKE_PAYMENTS not in perms:
        raise ObjectNotFoundException("Invoice not found")
    if fp.MAKE_PAYMENTS not in perms:
        raise ForbiddenException("You do not have permission to make payments")


@transaction.atomic
def initiate_payment(
    user, invoice_id, provider_key, amount=None, payment_method="", idempotency_key=""
):
    if idempotency_key:
        existing = Payment.objects.filter(customer=user, idempotency_key=idempotency_key).first()
        if existing:
            return existing, False
    invoice = invoice_uc.get_locked(invoice_id)
    _require_payer(user, invoice)
    if invoice.status in (Invoice.Status.PAID, Invoice.Status.REFUNDED):
        raise ConflictException(f"This invoice is {invoice.status}")
    provider = get_provider(provider_key)
    in_flight = Payment.objects.filter(invoice=invoice, status__in=Payment.OPEN).aggregate(
        s=Sum("amount")
    )["s"] or Decimal("0.00")
    remaining = invoice.balance_due - in_flight
    amount = money(amount) if amount is not None else remaining
    if amount <= 0:
        raise InvalidInputException(
            "Nothing left to pay on this invoice (a payment is already in progress)"
        )
    if amount > remaining:
        raise InvalidInputException(f"Amount exceeds the remaining balance of {remaining}")
    payment = Payment(
        invoice=invoice,
        customer=user,
        amount=amount,
        payment_method=payment_method or provider.methods[0],
        provider=provider.key,
        provider_reference=secrets.token_hex(16),
        idempotency_key=idempotency_key,
    )
    payment.provider_data = provider.initiate(payment)
    payment.status = P.PENDING
    try:
        with transaction.atomic():
            payment.save()
    except IntegrityError:
        existing = Payment.objects.filter(customer=user, idempotency_key=idempotency_key).first()
        if existing:
            return existing, False
        raise ConflictException("Could not create the payment") from None
    invoice_uc.recompute_status(invoice)
    audit.record(
        user,
        "payment.initiated",
        payment,
        new={"amount": str(amount), "provider": provider.key, "invoice": invoice.pk},
    )
    return payment, True


def apply_verification(payment_id, result, actor=None, via="verify"):
    """Apply a provider verification to a payment, exactly once.

    The state machine is monotonic: once SUCCEEDED/FAILED/CANCELLED a payment is
    never changed again, so a duplicate callback or a repeated verify is a no-op
    (SRS §12.13).
    """
    with transaction.atomic():
        payment = Payment.objects.select_for_update(of=("self",)).filter(pk=payment_id).first()
        if payment is None:
            raise ObjectNotFoundException("Payment not found")
        if payment.status in Payment.TERMINAL:
            return payment
        invoice = invoice_uc.get_locked(payment.invoice_id)
        payment.raw_response = result.raw or {}
        if result.status == "succeeded":
            if result.amount is not None and money(result.amount) != payment.amount:
                payment.status, payment.failure_reason = (
                    P.FAILED,
                    "Amount reported by the provider does not match",
                )
            else:
                payment.status = P.SUCCEEDED
                payment.paid_at = payment.verified_at = timezone.now()
                payment.provider_transaction_id = result.transaction_id or ""
                try:
                    with transaction.atomic():
                        payment.save()
                except IntegrityError:
                    payment.provider_transaction_id = ""
                    payment.status, payment.paid_at, payment.verified_at = P.FAILED, None, None
                    payment.failure_reason = (
                        "This gateway transaction was already used for another payment"
                    )
        elif result.status == "failed":
            payment.status, payment.failure_reason = P.FAILED, (result.reason or "Declined")[:300]
        else:
            payment.status = P.PENDING
        payment.save()
        invoice_uc.recompute_status(invoice)
        audit.record(
            actor,
            f"payment.{payment.status}",
            payment,
            new={"via": via, "txn": payment.provider_transaction_id},
        )
        if payment.status == P.SUCCEEDED:
            notify(
                payment.customer,
                ntypes.PAYMENT_RECEIVED,
                "Payment received",
                f"NPR {payment.amount} for {invoice.invoice_number}.",
                related=payment,
            )
            notify_staff(
                "manage_payments",
                ntypes.PAYMENT_RECEIVED,
                "Payment received",
                f"{invoice.invoice_number}: NPR {payment.amount}",
                related=payment,
            )
        return payment


def verify_payment(user, payment_id):
    """Client says "I paid" — we do not believe it; we ask the provider."""
    payment = Payment.objects.select_related("invoice").filter(pk=payment_id).first()
    if payment is None:
        raise ObjectNotFoundException("Payment not found")
    perms = parent_permissions(user, payment.invoice.parent_id)
    if (
        fp.VIEW_INVOICES not in perms
        and fp.MAKE_PAYMENTS not in perms
        and payment.customer_id != user.pk
    ):
        raise ObjectNotFoundException("Payment not found")
    return reverify(payment.pk, user)


def reverify(payment_id, actor=None):
    payment = Payment.objects.get(pk=payment_id)
    if payment.status in Payment.TERMINAL:
        return payment
    result = get_provider(payment.provider).verify(payment)
    return apply_verification(payment.pk, result, actor, via="verify")


def handle_webhook(provider_key, headers, raw_body: bytes):
    provider = get_provider(provider_key)
    data = provider.parse_webhook(headers, raw_body)  # authenticates; raises on a bad signature
    event, created = PaymentWebhookEvent.objects.get_or_create(
        provider=provider_key, event_id=data.event_id, defaults={"payload": data.payload}
    )
    if not created and event.processed_at:
        return event, "duplicate"
    payment = Payment.objects.filter(
        provider=provider_key, provider_reference=data.provider_reference
    ).first()
    if payment is None:
        PaymentWebhookEvent.objects.filter(pk=event.pk).update(
            processed_at=timezone.now(), result="unknown payment"
        )
        return event, "unknown"
    # The callback only *prompts* verification; the provider answers, not the callback body.
    reverify(payment.pk, None)
    PaymentWebhookEvent.objects.filter(pk=event.pk).update(processed_at=timezone.now(), result="ok")
    return event, "processed"


@transaction.atomic
def admin_confirm_manual(admin, payment_id, transaction_reference, confirm=True, reason=""):
    from .providers import VerifyResult

    payment = Payment.objects.select_related("invoice").filter(pk=payment_id).first()
    if payment is None:
        raise ObjectNotFoundException("Payment not found")
    if not get_provider(payment.provider).manual:
        raise ConflictException("This payment is verified automatically by its provider")
    if confirm:
        if not transaction_reference.strip():
            raise InvalidInputException("transaction_reference is required")
        result = VerifyResult(
            status="succeeded",
            transaction_id=transaction_reference.strip(),
            amount=str(payment.amount),
            raw={"confirmed_by": admin.pk},
        )
    else:
        result = VerifyResult(
            status="failed", reason=reason or "Rejected by finance", raw={"rejected_by": admin.pk}
        )
    return apply_verification(payment_id, result, admin, via="admin")


# ------------------------------------------------------------------ refunds
@transaction.atomic
def request_refund(user, payment_id, amount, reason):
    payment = (
        Payment.objects.select_for_update(of=("self",))
        .select_related("invoice")
        .filter(pk=payment_id)
        .first()
    )
    if payment is None:
        raise ObjectNotFoundException("Payment not found")
    _require_payer(user, payment.invoice)
    if payment.status != P.SUCCEEDED:
        raise ConflictException("Only a successful payment can be refunded")
    if not (reason or "").strip():
        raise InvalidInputException("A reason is required")
    amount = money(amount) if amount is not None else payment.amount
    committed = payment.refunds.filter(status__in=["requested", "processed"]).aggregate(
        s=Sum("amount")
    )["s"] or Decimal("0.00")
    if amount <= 0 or committed + amount > payment.amount:
        raise InvalidInputException("Refund amount exceeds what was paid")
    refund = Refund.objects.create(
        payment=payment, amount=amount, reason=reason[:500], requested_by=user
    )
    invoice = invoice_uc.get_locked(payment.invoice_id)
    invoice.status = Invoice.Status.REFUND_REQUESTED
    invoice.save(update_fields=["status", "updated_at"])
    audit.record(user, "refund.requested", refund, new={"amount": str(amount), "reason": reason})
    notify_staff(
        "manage_refunds",
        ntypes.GENERAL,
        "Refund requested",
        f"{payment.invoice.invoice_number}: NPR {amount}",
        related=refund,
    )
    return refund


@transaction.atomic
def process_refund(admin, refund_id, approve, note="", provider_refund_id=""):
    refund = (
        Refund.objects.select_for_update(of=("self",))
        .select_related("payment")
        .filter(pk=refund_id)
        .first()
    )
    if refund is None:
        raise ObjectNotFoundException("Refund not found")
    if refund.status != Refund.Status.REQUESTED:
        raise ConflictException(f"This refund is already {refund.status}")
    if not approve and not note.strip():
        raise InvalidInputException("A note is required to reject a refund")
    refund.status = Refund.Status.PROCESSED if approve else Refund.Status.REJECTED
    refund.processed_by, refund.processed_at = admin, timezone.now()
    refund.decision_note, refund.provider_refund_id = note[:500], provider_refund_id[:100]
    refund.save()
    invoice = invoice_uc.get_locked(refund.payment.invoice_id)
    invoice.status = Invoice.Status.GENERATED  # neutral; recompute derives the real state
    invoice_uc.recompute_status(invoice)
    audit.record(
        admin, f"refund.{refund.status}", refund, new={"amount": str(refund.amount), "note": note}
    )
    notify(
        refund.requested_by,
        ntypes.GENERAL,
        f"Refund {refund.status}",
        note or f"NPR {refund.amount}",
        related=refund,
    )
    return refund


def reconcile_pending(older_than_minutes=10) -> int:
    """Periodic: ask the provider about payments still pending."""
    cutoff = timezone.now() - __import__("datetime").timedelta(minutes=older_than_minutes)
    n = 0
    for p in Payment.objects.filter(status__in=Payment.OPEN, created_at__lte=cutoff):
        try:
            if not get_provider(p.provider).manual:
                reverify(p.pk)
                n += 1
        except Exception:  # noqa: BLE001 - one bad payment must not stop the sweep
            continue
    return n
