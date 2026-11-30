from django.conf import settings
from django.db import models


class TaskAssignment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending acknowledgement"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        DECLINED = "declined", "Declined"
        REASSIGNED = "reassigned", "Reassigned"
        CANCELLED = "cancelled", "Cancelled"
        COMPLETED = "completed", "Completed"

    OPEN = ("pending", "acknowledged")

    task = models.ForeignKey("tasks.Task", on_delete=models.CASCADE, related_name="assignments")
    assistant = models.ForeignKey(
        "assistants.Assistant", on_delete=models.PROTECT, related_name="assignments"
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    assigned_at = models.DateTimeField(auto_now_add=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.PENDING)
    assignment_note = models.CharField(max_length=500, blank=True)
    reassignment_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ("-assigned_at", "-id")
        constraints = [
            # A task has at most one live assignment; history rows are kept.
            models.UniqueConstraint(
                fields=["task"],
                condition=models.Q(status__in=["pending", "acknowledged"]),
                name="assignment_one_open_per_task",
            ),
        ]
        indexes = [models.Index(fields=["assistant", "status"], name="assignment_assistant_status")]

    def __str__(self):
        return f"TaskAssignment {self.pk}"
