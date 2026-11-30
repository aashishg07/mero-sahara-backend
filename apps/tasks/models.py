from django.conf import settings
from django.contrib.gis.db import models as gis
from django.db import models

from common.utils import DateTimeStamp


class Task(DateTimeStamp):
    class Status(models.TextChoices):
        CREATED = "created", "Created"
        AWAITING_ASSIGNMENT = "awaiting_assignment", "Awaiting assignment"
        ASSIGNED = "assigned", "Assigned"
        ACCEPTED = "accepted", "Accepted"
        SCHEDULED = "scheduled", "Scheduled"
        IN_PROGRESS = "in_progress", "In progress"
        PAUSED = "paused", "Paused"
        AWAITING_COMPLETION_REVIEW = "awaiting_completion_review", "Awaiting completion review"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        DISPUTED = "disputed", "Disputed"

    # An assistant is "doing" a task in these states — the one-active-task rule.
    ACTIVE_STATUSES = ("in_progress", "paused")
    # States that occupy the assistant's calendar for overlap checks.
    OCCUPYING_STATUSES = ("assigned", "accepted", "scheduled", "in_progress", "paused")

    request = models.OneToOneField(
        "service_requests.ServiceRequest", on_delete=models.PROTECT, related_name="task"
    )
    family = models.ForeignKey("families.Family", on_delete=models.PROTECT, related_name="tasks")
    parent = models.ForeignKey("parents.Parent", on_delete=models.PROTECT, related_name="tasks")
    service = models.ForeignKey("services.Service", on_delete=models.PROTECT, related_name="tasks")
    quotation = models.ForeignKey(
        "service_requests.Quotation", null=True, on_delete=models.PROTECT, related_name="+"
    )
    # Customer-facing platform rate agreed in the approved quotation. Invoices
    # bill at THIS rate so a later catalog change cannot reprice finished work.
    hourly_service_rate = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(
        max_length=30, choices=Status.choices, default=Status.AWAITING_ASSIGNMENT, db_index=True
    )
    assistant = models.ForeignKey(
        "assistants.Assistant",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="tasks",
    )
    scheduled_start = models.DateTimeField()
    scheduled_end = models.DateTimeField()
    actual_start = models.DateTimeField(null=True, blank=True)
    actual_end = models.DateTimeField(null=True, blank=True)
    arrived_at = models.DateTimeField(null=True, blank=True)
    # Set when the assistant leaves for the task; the family can follow them
    # live from here until arrived_at.
    trip_started_at = models.DateTimeField(null=True, blank=True)
    arrival_confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    arrival_confirmed_at = models.DateTimeField(null=True, blank=True)
    location_address = models.CharField(max_length=500, blank=True)
    location = gis.PointField(null=True, blank=True, srid=4326, geography=True)
    completion_report = models.TextField(blank=True)
    completion_submitted_at = models.DateTimeField(null=True, blank=True)
    completion_confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    completion_confirmed_at = models.DateTimeField(null=True, blank=True)
    status_note = models.CharField(max_length=500, blank=True)

    class Meta:
        constraints = [
            # DATABASE-level one-active-task rule: two tasks in an active state
            # can never share an assistant, whatever the application does.
            models.UniqueConstraint(
                fields=["assistant"],
                condition=models.Q(status__in=["in_progress", "paused"]),
                name="task_one_active_per_assistant",
            ),
            models.CheckConstraint(
                condition=models.Q(scheduled_start__lt=models.F("scheduled_end")),
                name="task_schedule_order",
            ),
        ]
        indexes = [
            models.Index(fields=["assistant", "status"], name="task_assistant_status"),
            models.Index(fields=["parent", "-created_at"], name="task_parent_idx"),
            models.Index(fields=["scheduled_start"], name="task_scheduled_idx"),
        ]

    def __str__(self):
        return f"Task {self.pk} ({self.status})"


class TaskAttachment(models.Model):
    class Type(models.TextChoices):
        EVIDENCE = "evidence", "Evidence"
        REPORT = "report", "Report"
        DOCUMENT = "document", "Document"

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="attachments")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    file = models.FileField(upload_to="tasks/attachments/")
    attachment_type = models.CharField(max_length=10, choices=Type.choices, default=Type.EVIDENCE)
    description = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)

    def __str__(self):
        return f"TaskAttachment {self.pk}"


class TaskEvent(models.Model):
    """Immutable log of everything that happens to a task (SRS §4.11)."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="events")
    event_type = models.CharField(max_length=50)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    previous_status = models.CharField(max_length=30, blank=True)
    new_status = models.CharField(max_length=30, blank=True)
    description = models.CharField(max_length=500, blank=True)
    attachment = models.ForeignKey(
        TaskAttachment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self):
        return f"TaskEvent {self.pk}"


class TaskLocation(models.Model):
    """Assistant position samples, collected only during a task and disclosed to
    the assistant. Operations staff can read them all. Family members see only
    the live trip (context "travel", between trip_started_at and arrived_at) —
    a product decision that extends SRS §10.3 for arrival tracking."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="locations")
    assistant = models.ForeignKey(
        "assistants.Assistant", on_delete=models.CASCADE, related_name="+"
    )
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    # travel / arrival / start / complete / sample
    context = models.CharField(max_length=20, blank=True)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("recorded_at",)

    def __str__(self):
        return f"TaskLocation {self.pk}"


class TaskReminder(models.Model):
    """One row per reminder sent (60/30/10 minutes before start), so the
    periodic job never sends the same reminder twice."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="reminders")
    minutes_before = models.PositiveSmallIntegerField()
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["task", "minutes_before"], name="task_reminder_once"),
        ]

    def __str__(self):
        return f"TaskReminder {self.task_id}-{self.minutes_before}"
