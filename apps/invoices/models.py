from django.conf import settings
from django.db import models

from common.utils import DateTimeStamp


class InvoiceSequence(models.Model):
    """Per-year counter, row-locked when issuing so numbers never collide or skip."""

    year = models.PositiveIntegerField(primary_key=True)
    last_number = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"InvoiceSequence {self.pk}"


class Invoice(DateTimeStamp):
    class Status(models.TextChoices):
        GENERATED = "invoice_generated", "Invoice generated"
        PAYMENT_PENDING = "payment_pending", "Payment pending"
        PARTIALLY_PAID = "partially_paid", "Partially paid"
        PAID = "paid", "Paid"
        OVERDUE = "overdue", "Overdue"
        REFUND_REQUESTED = "refund_requested", "Refund requested"
        REFUNDED = "refunded", "Refunded"
        DISPUTED = "disputed", "Disputed"

    invoice_number = models.CharField(max_length=30, unique=True)
    task = models.OneToOneField("tasks.Task", on_delete=models.PROTECT, related_name="invoice")
    family = models.ForeignKey("families.Family", on_delete=models.PROTECT, related_name="invoices")
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="invoices"
    )
    parent = models.ForeignKey("parents.Parent", on_delete=models.PROTECT, related_name="invoices")
    approved_hours = models.DecimalField(max_digits=6, decimal_places=2)
    hourly_service_rate = models.DecimalField(max_digits=10, decimal_places=2)
    service_amount = models.DecimalField(max_digits=12, decimal_places=2)
    additional_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    expense_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_rate_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default="NPR")
    quoted_total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    exceeds_quotation = models.BooleanField(default=False)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.GENERATED, db_index=True
    )
    issued_at = models.DateTimeField()
    due_at = models.DateTimeField()
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(total_amount__gte=0), name="invoice_total_nonneg"
            ),
            models.CheckConstraint(
                condition=models.Q(amount_paid__gte=0), name="invoice_paid_nonneg"
            ),
        ]
        indexes = [
            models.Index(fields=["customer", "-issued_at"], name="invoice_customer_idx"),
            models.Index(fields=["status", "due_at"], name="invoice_status_due"),
        ]

    @property
    def balance_due(self):
        return self.total_amount - self.amount_paid

    def __str__(self):
        return f"Invoice {self.pk}"


class InvoiceLineItem(models.Model):
    class ItemType(models.TextChoices):
        SERVICE = "service", "Service"
        ADDITIONAL = "additional_charge", "Additional charge"
        EXPENSE = "expense", "Expense"

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="line_items")
    description = models.CharField(max_length=300)
    quantity = models.DecimalField(max_digits=8, decimal_places=2, default=1)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    item_type = models.CharField(max_length=20, choices=ItemType.choices)
    expense = models.ForeignKey(
        "expenses.Expense", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ("id",)

    def __str__(self):
        return f"InvoiceLineItem {self.pk}"
