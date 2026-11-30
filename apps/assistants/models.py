from django.conf import settings
from django.contrib.gis.db import models as gis
from django.db import models
from django.utils import timezone

from common.exceptions import ConflictException
from common.utils import DateTimeStamp


class Assistant(DateTimeStamp):
    class Verification(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        UNDER_REVIEW = "under_review", "Under review"
        ADDITIONAL_INFO = "additional_info_required", "Additional information required"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Rejected"
        SUSPENDED = "suspended", "Suspended"
        DEACTIVATED = "deactivated", "Deactivated"

    class Availability(models.TextChoices):
        AVAILABLE = "available", "Available"
        ASSIGNED = "assigned", "Assigned"
        BUSY = "busy", "Busy"
        ON_BREAK = "on_break", "On break"
        UNAVAILABLE = "unavailable", "Unavailable"
        SUSPENDED = "suspended", "Suspended"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assistant"
    )
    verification_status = models.CharField(
        max_length=30, choices=Verification.choices, default=Verification.DRAFT, db_index=True
    )
    availability_status = models.CharField(
        max_length=20, choices=Availability.choices, default=Availability.UNAVAILABLE, db_index=True
    )
    bio = models.TextField(blank=True)
    # Free-text qualifications (education, training, certificates, past work).
    qualifications = models.TextField(blank=True)
    years_of_experience = models.PositiveSmallIntegerField(null=True, blank=True)
    # Comma-separated, normalized lower-case tags (see assistants/tags.py).
    # Matched against Service.specialty_tags to route requests to specialists.
    specialties = models.TextField(blank=True)
    address = models.CharField(max_length=500, blank=True)
    location = gis.PointField(null=True, blank=True, srid=4326, geography=True)
    service_areas = models.ManyToManyField(
        "services.ServiceArea", blank=True, related_name="assistants"
    )
    profile_photo = models.ImageField(upload_to="assistants/photos/", null=True, blank=True)
    emergency_contact_name = models.CharField(max_length=150, blank=True)
    emergency_contact_phone = models.CharField(max_length=20, blank=True)
    emergency_contact_relationship = models.CharField(max_length=50, blank=True)
    # Payout destination. Method/provider is an open business decision (§15), so
    # these stay free-form.
    payout_method = models.CharField(max_length=30, blank=True)
    payout_account_name = models.CharField(max_length=150, blank=True)
    payout_account_number = models.CharField(max_length=60, blank=True)
    payout_bank_name = models.CharField(max_length=100, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    status_note = models.CharField(max_length=500, blank=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["verification_status", "availability_status"], name="assistant_elig_idx"
            )
        ]

    @property
    def is_verified(self):
        return self.verification_status == self.Verification.VERIFIED

    def __str__(self):
        return f"Assistant {self.user_id}"


class AssistantSkill(models.Model):
    assistant = models.ForeignKey(Assistant, on_delete=models.CASCADE, related_name="skills")
    category = models.ForeignKey(
        "services.ServiceCategory", on_delete=models.CASCADE, related_name="+"
    )
    proficiency_level = models.PositiveSmallIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["assistant", "category"], name="assistantskill_uniq"),
            models.CheckConstraint(
                condition=models.Q(proficiency_level__gte=1, proficiency_level__lte=5),
                name="assistantskill_level",
            ),
        ]

    def __str__(self):
        return f"AssistantSkill {self.pk}"


class AvailabilitySlot(models.Model):
    """Recurring weekly availability window (local Asia/Kathmandu time)."""

    assistant = models.ForeignKey(Assistant, on_delete=models.CASCADE, related_name="slots")
    weekday = models.PositiveSmallIntegerField(help_text="0=Monday … 6=Sunday")
    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        ordering = ("weekday", "start_time")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(start_time__lt=models.F("end_time")),
                name="slot_start_before_end",
            ),
            models.CheckConstraint(
                condition=models.Q(weekday__gte=0, weekday__lte=6), name="slot_weekday_range"
            ),
        ]

    def __str__(self):
        return f"AvailabilitySlot {self.pk}"


class AssistantDocument(DateTimeStamp):
    class DocType(models.TextChoices):
        CITIZENSHIP = "citizenship", "Citizenship certificate"
        PASSPORT = "passport", "Passport"
        DRIVING_LICENSE = "driving_license", "Driving licence"
        POLICE_CLEARANCE = "police_clearance", "Police clearance"
        CERTIFICATE = "certificate", "Training / certificate"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    IDENTITY_TYPES = ("citizenship", "passport", "driving_license")

    assistant = models.ForeignKey(Assistant, on_delete=models.CASCADE, related_name="documents")
    document_type = models.CharField(max_length=30, choices=DocType.choices)
    file = models.FileField(upload_to="assistants/documents/")  # default storage = private
    verification_status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=500, blank=True)

    def __str__(self):
        return f"AssistantDocument {self.pk}"


class AssistantRate(models.Model):
    """What the assistant EARNS per hour — never the customer's rate (see
    services.ServiceRate). Versioned by effective date; compensation snapshots
    the rate it used, so a later change cannot alter an approved amount."""

    assistant = models.ForeignKey(Assistant, on_delete=models.CASCADE, related_name="rates")
    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2)
    effective_from = models.DateTimeField()
    effective_until = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-effective_from",)
        constraints = [
            models.UniqueConstraint(
                fields=["assistant", "effective_from"], name="assistantrate_uniq"
            ),
            models.CheckConstraint(
                condition=models.Q(hourly_rate__gt=0), name="assistantrate_positive"
            ),
        ]

    @classmethod
    def rate_for(cls, assistant, at=None):
        at = at or timezone.now()
        row = (
            cls.objects.filter(assistant=assistant, effective_from__lte=at)
            .filter(models.Q(effective_until__isnull=True) | models.Q(effective_until__gt=at))
            .first()
        )
        return row.hourly_rate if row else None

    @classmethod
    def set_rate(cls, assistant, hourly_rate, effective_from=None, created_by=None):
        effective_from = effective_from or timezone.now()
        latest = cls.objects.select_for_update(of=("self",)).filter(assistant=assistant).first()
        if latest and effective_from <= latest.effective_from:
            raise ConflictException("effective_from must be later than the latest existing rate")
        if latest and (latest.effective_until is None or latest.effective_until > effective_from):
            latest.effective_until = effective_from
            latest.save(update_fields=["effective_until"])
        return cls.objects.create(
            assistant=assistant,
            hourly_rate=hourly_rate,
            effective_from=effective_from,
            created_by=created_by,
        )

    def __str__(self):
        return f"AssistantRate {self.pk}"


class VerificationEvent(models.Model):
    """History of verification decisions (SRS §11.3 step 7)."""

    assistant = models.ForeignKey(
        Assistant, on_delete=models.CASCADE, related_name="verification_events"
    )
    from_status = models.CharField(max_length=30)
    to_status = models.CharField(max_length=30)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    note = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")

    def __str__(self):
        return f"VerificationEvent {self.pk}"
