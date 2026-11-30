from django.conf import settings
from django.db import models

from common.utils import DateTimeStamp


class WorkSession(DateTimeStamp):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ENDED = "ended", "Ended"

    task = models.ForeignKey("tasks.Task", on_delete=models.PROTECT, related_name="work_sessions")
    assistant = models.ForeignKey(
        "assistants.Assistant", on_delete=models.PROTECT, related_name="work_sessions"
    )
    # Always the SERVER clock. Clients never supply times or durations.
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    # Net working seconds (elapsed minus breaks); filled when the session ends.
    calculated_duration = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    source = models.CharField(max_length=20, default="mobile_app")
    start_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    start_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    end_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    end_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    audit_meta = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("started_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["task"],
                condition=models.Q(status="active"),
                name="worksession_one_active_per_task",
            ),
            models.UniqueConstraint(
                fields=["assistant"],
                condition=models.Q(status="active"),
                name="worksession_one_active_per_assistant",
            ),
            models.CheckConstraint(
                condition=models.Q(ended_at__isnull=True)
                | models.Q(ended_at__gte=models.F("started_at")),
                name="worksession_end_after_start",
            ),
        ]

    def __str__(self):
        return f"WorkSession {self.pk}"


class WorkBreak(models.Model):
    """Time that is NOT working time: excluded from billable and compensable hours."""

    work_session = models.ForeignKey(WorkSession, on_delete=models.CASCADE, related_name="breaks")
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ("started_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["work_session"],
                condition=models.Q(ended_at__isnull=True),
                name="workbreak_one_open_per_session",
            ),
        ]

    def __str__(self):
        return f"WorkBreak {self.pk}"


class WorkingHoursApproval(DateTimeStamp):
    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted (awaiting administrator)"
        AWAITING_CONFIRMATION = "awaiting_confirmation", "Awaiting parent/customer confirmation"
        CONFIRMED = "confirmed", "Confirmed (awaiting administrator)"
        RETURNED = "returned", "Returned to assistant"
        APPROVED = "approved", "Approved"
        DISPUTED = "disputed", "Disputed"

    task = models.OneToOneField(
        "tasks.Task", on_delete=models.PROTECT, related_name="hours_approval"
    )
    submitted_hours = models.DecimalField(max_digits=6, decimal_places=2)
    calculated_hours = models.DecimalField(max_digits=6, decimal_places=2)
    approved_hours = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    status = models.CharField(
        max_length=25, choices=Status.choices, default=Status.SUBMITTED, db_index=True
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    adjustment_reason = models.CharField(max_length=500, blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmation_comment = models.CharField(max_length=500, blank=True)
    assistant_note = models.CharField(max_length=500, blank=True)

    def __str__(self):
        return f"WorkingHoursApproval {self.pk}"


class WorkingHoursAdjustment(models.Model):
    """Every change to approved hours leaves a row — the original is never
    silently rewritten (SRS §9.4)."""

    approval = models.ForeignKey(
        WorkingHoursApproval, on_delete=models.CASCADE, related_name="adjustments"
    )
    previous_hours = models.DecimalField(max_digits=6, decimal_places=2)
    new_hours = models.DecimalField(max_digits=6, decimal_places=2)
    reason = models.CharField(max_length=500)
    adjusted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    after_approval = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self):
        return f"WorkingHoursAdjustment {self.pk}"
