from django.conf import settings
from django.db import models

from common.utils import DateTimeStamp


class ExpenseCategory(DateTimeStamp):
    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=300, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)
        verbose_name_plural = "expense categories"

    def __str__(self):
        return self.name


class Expense(DateTimeStamp):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    task = models.ForeignKey("tasks.Task", on_delete=models.PROTECT, related_name="expenses")
    assistant = models.ForeignKey(
        "assistants.Assistant", on_delete=models.PROTECT, related_name="expenses"
    )
    category = models.ForeignKey(ExpenseCategory, on_delete=models.PROTECT, related_name="expenses")
    description = models.CharField(max_length=300)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="NPR")
    receipt_file = models.FileField(upload_to="expenses/receipts/", null=True, blank=True)
    approval_status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=500, blank=True)
    review_notes = models.CharField(max_length=500, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="expense_amount_positive")
        ]
        indexes = [models.Index(fields=["task", "approval_status"], name="expense_task_status")]

    def __str__(self):
        return f"Expense {self.pk}"
