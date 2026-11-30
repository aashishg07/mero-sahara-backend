from django.conf import settings
from django.contrib.gis.db import models as gis
from django.db import models
from django.utils import timezone

from common.exceptions import ConflictException
from common.utils import DateTimeStamp


class ServiceArea(DateTimeStamp):
    """A serviceable region (Kathmandu / Lalitpur / Bhaktapur at launch).

    `boundary` is optional PostGIS geometry; new cities are new rows, not code.
    """

    name = models.CharField(max_length=120, unique=True)
    city = models.CharField(max_length=120, blank=True)
    boundary = gis.PolygonField(null=True, blank=True, srid=4326)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class ServiceCategory(DateTimeStamp):
    name = models.CharField(max_length=150, unique=True)
    name_ne = models.CharField(max_length=150, blank=True)
    description = models.TextField(blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("sort_order", "name")
        verbose_name_plural = "service categories"

    def __str__(self):
        return self.name


class Service(DateTimeStamp):
    category = models.ForeignKey(ServiceCategory, on_delete=models.PROTECT, related_name="services")
    name = models.CharField(max_length=150)
    name_ne = models.CharField(max_length=150, blank=True)
    description = models.TextField(blank=True)
    minimum_duration_minutes = models.PositiveIntegerField(default=60)
    # Comma-separated keywords matched against assistants' specialty tags.
    specialty_tags = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("category__sort_order", "name")
        constraints = [
            models.UniqueConstraint(fields=["category", "name"], name="service_category_name_uniq")
        ]

    def __str__(self):
        return self.name

    def rate_at(self, at=None):
        """Platform hourly service rate in force at `at` (default: now)."""
        return ServiceRate.rate_for(self, at)


class ServiceRate(models.Model):
    """Customer-facing platform hourly rate, versioned by effective date.

    Never edited in place: a new row closes the previous one, so invoices and
    quotations that snapshot a rate stay reproducible (SRS §6.5). This is
    deliberately a different table from `assistants.AssistantRate` — the rate
    the customer pays and the rate the assistant earns must never mix.
    """

    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="rates")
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
            models.UniqueConstraint(fields=["service", "effective_from"], name="servicerate_uniq"),
            models.CheckConstraint(
                condition=models.Q(hourly_rate__gt=0), name="servicerate_positive"
            ),
        ]
        indexes = [models.Index(fields=["service", "-effective_from"], name="servicerate_lookup")]

    @classmethod
    def rate_for(cls, service, at=None):
        at = at or timezone.now()
        row = (
            cls.objects.filter(service=service, effective_from__lte=at)
            .filter(models.Q(effective_until__isnull=True) | models.Q(effective_until__gt=at))
            .first()
        )
        return row.hourly_rate if row else None

    @classmethod
    def set_rate(cls, service, hourly_rate, effective_from=None, created_by=None):
        """Close the open rate and open a new one. Future-dated rates are allowed."""
        effective_from = effective_from or timezone.now()
        latest = cls.objects.select_for_update(of=("self",)).filter(service=service).first()
        if latest and effective_from <= latest.effective_from:
            raise ConflictException("effective_from must be later than the latest existing rate")
        if latest and (latest.effective_until is None or latest.effective_until > effective_from):
            latest.effective_until = effective_from
            latest.save(update_fields=["effective_until"])
        return cls.objects.create(
            service=service,
            hourly_rate=hourly_rate,
            effective_from=effective_from,
            created_by=created_by,
        )

    def __str__(self):
        return f"ServiceRate {self.pk}"


class PlatformConfig(models.Model):
    """Singleton of business-policy knobs for decisions the SRS leaves open (§15).

    Everything here is a default that can change without a deploy, so pricing,
    rounding, tax and the working-hours confirmation workflow stay configurable
    until the business decides.
    """

    class HoursConfirmation(models.TextChoices):
        ADMIN_ONLY = "admin_only", "Administrator approves"
        PARENT = "parent", "Parent confirms, then administrator approves"
        CUSTOMER = "customer", "Customer confirms, then administrator approves"

    currency = models.CharField(max_length=3, default="NPR")
    tax_rate_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    tax_label = models.CharField(max_length=30, default="VAT")
    invoice_due_days = models.PositiveIntegerField(default=7)
    quotation_validity_days = models.PositiveIntegerField(default=7)
    minimum_billable_minutes = models.PositiveIntegerField(default=0)
    billing_rounding_minutes = models.PositiveIntegerField(
        default=1, help_text="Round billable time UP to this many minutes (1 = no rounding)"
    )
    hours_confirmation = models.CharField(
        max_length=20, choices=HoursConfirmation.choices, default=HoursConfirmation.ADMIN_ONLY
    )
    invitation_ttl_hours = models.PositiveIntegerField(default=72)
    max_counter_offer_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=10,
        help_text="How far above the family's offer an assistant may ask (open job board)",
    )
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    @classmethod
    def get(cls) -> "PlatformConfig":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def __str__(self):
        return f"PlatformConfig {self.pk}"
