from django.conf import settings
from django.contrib.gis.db import models as gis
from django.db import models

from common.utils import DateTimeStamp


class ServiceRequest(DateTimeStamp):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        # Priced by the family and visible to matching assistants (open job board).
        OPEN = "open", "Open for assistants"
        UNDER_REVIEW = "under_review", "Under review"
        CLARIFICATION_REQUIRED = "clarification_required", "Clarification required"
        QUOTATION_PREPARED = "quotation_prepared", "Quotation prepared"
        AWAITING_APPROVAL = "awaiting_approval", "Awaiting approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"
        CONVERTED = "converted_to_task", "Converted to task"

    TERMINAL = ("rejected", "cancelled", "converted_to_task")

    # The family this request is made under; it is who ends up billed.
    family = models.ForeignKey("families.Family", on_delete=models.PROTECT, related_name="requests")
    parent = models.ForeignKey("parents.Parent", on_delete=models.PROTECT, related_name="requests")
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    service = models.ForeignKey(
        "services.Service", on_delete=models.PROTECT, related_name="requests"
    )
    description = models.TextField()
    preferred_date = models.DateField()
    preferred_time = models.TimeField(null=True, blank=True)
    expected_duration_minutes = models.PositiveIntegerField(default=60)
    location_address = models.CharField(max_length=500, blank=True)
    location = gis.PointField(null=True, blank=True, srid=4326, geography=True)
    additional_instructions = models.TextField(blank=True)
    emergency_contact_name = models.CharField(max_length=150, blank=True)
    emergency_contact_phone = models.CharField(max_length=20, blank=True)
    status = models.CharField(
        max_length=30, choices=Status.choices, default=Status.DRAFT, db_index=True
    )
    status_note = models.CharField(max_length=500, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    # Open-job pricing: service amount for the expected duration, before tax and
    # expenses. suggested = catalog rate × duration; offered = what the family
    # puts on the board; agreed = what the job was taken at.
    suggested_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    offered_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    agreed_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["parent", "-created_at"], name="srvreq_parent_idx"),
            models.Index(fields=["family", "status"], name="srvreq_family_status"),
        ]

    def __str__(self):
        return f"ServiceRequest {self.pk}"


class RequestOffer(DateTimeStamp):
    """An assistant asking for more than the family's offer (capped, see
    PlatformConfig.max_counter_offer_percent). The family accepts or declines."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        WITHDRAWN = "withdrawn", "Withdrawn"
        EXPIRED = "expired", "Expired"

    request = models.ForeignKey(ServiceRequest, on_delete=models.CASCADE, related_name="offers")
    assistant = models.ForeignKey(
        "assistants.Assistant", on_delete=models.PROTECT, related_name="request_offers"
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    note = models.CharField(max_length=300, blank=True)
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["request", "assistant"],
                condition=models.Q(status="pending"),
                name="request_offer_one_pending",
            ),
        ]

    def __str__(self):
        return f"RequestOffer {self.pk}"


class RequestEvent(models.Model):
    """Who did what to a request, and when (SRS §4.6)."""

    request = models.ForeignKey(ServiceRequest, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    from_status = models.CharField(max_length=30, blank=True)
    to_status = models.CharField(max_length=30)
    note = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self):
        return f"RequestEvent {self.pk}"


class RequestAttachment(models.Model):
    request = models.ForeignKey(
        ServiceRequest, on_delete=models.CASCADE, related_name="attachments"
    )
    file = models.FileField(upload_to="requests/attachments/")
    original_name = models.CharField(max_length=255, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"RequestAttachment {self.pk}"


class Quotation(DateTimeStamp):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SENT = "sent", "Sent"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        SUPERSEDED = "superseded", "Superseded"
        EXPIRED = "expired", "Expired"

    LIVE = ("draft", "sent", "approved")

    request = models.ForeignKey(ServiceRequest, on_delete=models.CASCADE, related_name="quotations")
    version = models.PositiveIntegerField()
    estimated_hours = models.DecimalField(max_digits=6, decimal_places=2)
    hourly_service_rate = models.DecimalField(max_digits=10, decimal_places=2)
    estimated_service_amount = models.DecimalField(max_digits=12, decimal_places=2)
    estimated_expenses = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    additional_charges = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    additional_charges_note = models.CharField(max_length=300, blank=True)
    estimated_tax = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    estimated_total = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.DRAFT, db_index=True
    )
    valid_until = models.DateTimeField()
    conditions = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    prepared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-version",)
        constraints = [
            models.UniqueConstraint(fields=["request", "version"], name="quotation_version_uniq"),
            # Only one live quotation per request at any moment.
            models.UniqueConstraint(
                fields=["request"],
                condition=models.Q(status__in=["draft", "sent", "approved"]),
                name="quotation_one_live",
            ),
        ]

    def __str__(self):
        return f"Quotation {self.pk}"


class QuotationApproval(models.Model):
    class Decision(models.TextChoices):
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    quotation = models.ForeignKey(Quotation, on_delete=models.CASCADE, related_name="approvals")
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    decided_as_parent = models.BooleanField(default=False)
    decision = models.CharField(max_length=10, choices=Decision.choices)
    comments = models.TextField(blank=True)
    quotation_version = models.PositiveIntegerField()
    approved_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    decided_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-decided_at", "-id")

    def __str__(self):
        return f"QuotationApproval {self.pk}"
