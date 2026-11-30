from django.conf import settings
from django.db import models

from common.utils import DateTimeStamp


class SupportTicket(DateTimeStamp):
    class Category(models.TextChoices):
        ACCOUNT = "account", "Account problems"
        FAMILY_ACCESS = "family_access", "Family access"
        PARENT_PROFILE = "parent_profile", "Parent profile"
        ASSISTANT = "assistant", "Assistant concerns"
        SERVICE_REQUEST = "service_request", "Service request"
        PAYMENT = "payment", "Payment"
        REFUND = "refund", "Refund"
        TASK_DISPUTE = "task_dispute", "Task dispute"
        OTHER = "other", "Other"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        WAITING_ON_USER = "waiting_on_user", "Waiting on user"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="support_tickets"
    )
    parent = models.ForeignKey(
        "parents.Parent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    task = models.ForeignKey(
        "tasks.Task", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    category = models.CharField(max_length=20, choices=Category.choices)
    subject = models.CharField(max_length=200)
    description = models.TextField()
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_tickets",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["status", "priority"], name="ticket_status_priority")]

    def __str__(self):
        return f"SupportTicket {self.pk}"


class SupportMessage(models.Model):
    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    message = models.TextField()
    attachment = models.FileField(upload_to="support/attachments/", null=True, blank=True)
    is_internal = models.BooleanField(default=False)  # staff-only note, never shown to the user
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self):
        return f"SupportMessage {self.pk}"


class TicketEvent(models.Model):
    """Resolution history: status/priority/assignment changes."""

    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    event = models.CharField(max_length=40)
    detail = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self):
        return f"TicketEvent {self.pk}"
