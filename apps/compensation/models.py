from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum

from common.utils import DateTimeStamp


class Compensation(DateTimeStamp):
    """What the platform owes an assistant for one task.

    Created in the same transaction that approves the hours, already PAYABLE.
    Independent of the customer invoice: nothing here reads Invoice/Payment
    (SRS §4.16, §12.12). Rate and hours are snapshotted so later rate changes
    never alter it.
    """

    class Status(models.TextChoices):
        PENDING_APPROVAL = "pending_approval", "Pending approval"
        APPROVED = "approved", "Approved"
        PAYABLE = "payable", "Payable"
        PARTIALLY_PAID = "partially_paid", "Partially paid"
        PAID = "paid", "Paid"
        DISPUTED = "disputed", "Disputed"
        ADJUSTED = "adjusted", "Adjusted"

    task = models.OneToOneField("tasks.Task", on_delete=models.PROTECT, related_name="compensation")
    assistant = models.ForeignKey(
        "assistants.Assistant", on_delete=models.PROTECT, related_name="compensations"
    )
    approved_hours = models.DecimalField(max_digits=6, decimal_places=2)
    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PAYABLE, db_index=True
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    approved_at = models.DateTimeField()
    payable_at = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=["assistant", "status"], name="comp_assistant_status")]

    @property
    def adjustment_total(self) -> Decimal:
        return self.adjustments.aggregate(s=Sum("delta_amount"))["s"] or Decimal("0.00")

    @property
    def effective_amount(self) -> Decimal:
        return self.total_amount + self.adjustment_total

    @property
    def paid_amount(self) -> Decimal:
        return self.payouts.filter(payout_status="paid").aggregate(s=Sum("amount"))["s"] or Decimal(
            "0.00"
        )

    @property
    def reserved_amount(self) -> Decimal:
        """Paid + still-open payouts: what can no longer be paid out again."""
        return self.payouts.filter(payout_status__in=["pending", "paid"]).aggregate(
            s=Sum("amount")
        )["s"] or Decimal("0.00")

    @property
    def outstanding_amount(self) -> Decimal:
        return self.effective_amount - self.paid_amount

    def __str__(self):
        return f"Compensation {self.pk}"


class CompensationAdjustment(models.Model):
    compensation = models.ForeignKey(
        Compensation, on_delete=models.CASCADE, related_name="adjustments"
    )
    previous_hours = models.DecimalField(max_digits=6, decimal_places=2)
    new_hours = models.DecimalField(max_digits=6, decimal_places=2)
    delta_amount = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=500)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self):
        return f"CompensationAdjustment {self.pk}"


class AssistantPayout(DateTimeStamp):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    assistant = models.ForeignKey(
        "assistants.Assistant", on_delete=models.PROTECT, related_name="payouts"
    )
    compensation = models.ForeignKey(Compensation, on_delete=models.PROTECT, related_name="payouts")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_method = models.CharField(max_length=30)
    transaction_reference = models.CharField(max_length=100, blank=True)
    payout_status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    notes = models.CharField(max_length=500, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="payout_amount_positive"),
            models.UniqueConstraint(
                fields=["transaction_reference"],
                condition=~models.Q(transaction_reference=""),
                name="payout_reference_uniq",
            ),
        ]

    def __str__(self):
        return f"AssistantPayout {self.pk}"
