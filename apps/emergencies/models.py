from django.conf import settings
from django.contrib.gis.db import models as gis
from django.db import models

from common.utils import DateTimeStamp

# Shown by the apps next to every emergency entry point and returned by the API
# (SRS §4.20, §12.17). Do not soften or paraphrase it.
EMERGENCY_DISCLAIMER = (
    "Mero Sahara provides emergency reporting and coordination, not a guaranteed emergency response "
    "service. It does not guarantee immediate or 24/7 assistance. For life-threatening situations, "
    "contact local emergency services immediately."
)


class EmergencyIncident(DateTimeStamp):
    class Category(models.TextChoices):
        MEDICAL = "medical_emergency", "Medical emergency"
        UNREACHABLE = "parent_unreachable", "Parent unreachable"
        ACCIDENT = "accident_injury", "Accident or injury"
        ADMISSION = "hospital_admission", "Hospital admission"
        SAFETY = "assistant_safety", "Assistant safety concern"
        OTHER = "other_urgent", "Other urgent assistance"

    class Status(models.TextChoices):
        REPORTED = "reported", "Reported"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        IN_PROGRESS = "in_progress", "In progress"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    OPEN = ("reported", "acknowledged", "in_progress")

    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    parent = models.ForeignKey("parents.Parent", on_delete=models.PROTECT, related_name="incidents")
    task = models.ForeignKey(
        "tasks.Task", null=True, blank=True, on_delete=models.SET_NULL, related_name="incidents"
    )
    category = models.CharField(max_length=25, choices=Category.choices)
    description = models.TextField()
    location = gis.PointField(null=True, blank=True, srid=4326, geography=True)
    status = models.CharField(
        max_length=15, choices=Status.choices, default=Status.REPORTED, db_index=True
    )
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"EmergencyIncident {self.pk}"


class IncidentAttachment(models.Model):
    incident = models.ForeignKey(
        EmergencyIncident, on_delete=models.CASCADE, related_name="attachments"
    )
    file = models.FileField(upload_to="emergencies/attachments/")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"IncidentAttachment {self.pk}"


class EmergencyIncidentAction(models.Model):
    class ActionType(models.TextChoices):
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        CONTACTED_PARENT = "contacted_parent", "Contacted parent"
        CONTACTED_FAMILY = "contacted_family", "Contacted family"
        CONTACTED_SERVICES = "contacted_emergency_services", "Contacted emergency services"
        ASSISTANT_DISPATCHED = "assistant_dispatched", "Assistant dispatched"
        NOTE = "note", "Note"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    incident = models.ForeignKey(
        EmergencyIncident, on_delete=models.CASCADE, related_name="actions"
    )
    action_type = models.CharField(max_length=30, choices=ActionType.choices)
    description = models.TextField(blank=True)
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self):
        return f"EmergencyIncidentAction {self.pk}"
