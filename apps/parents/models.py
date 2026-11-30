from django.conf import settings
from django.contrib.gis.db import models as gis
from django.db import models

from common.utils import DateTimeStamp


class Parent(DateTimeStamp):
    """The person receiving assistance. Distinct from a parent's *login account*,
    which (optionally) links through ParentUserAccess."""

    class Gender(models.TextChoices):
        MALE = "male", "Male"
        FEMALE = "female", "Female"
        OTHER = "other", "Other"

    full_name = models.CharField(max_length=200)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=10, choices=Gender.choices, blank=True)
    phone_number = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    profile_photo = models.ImageField(upload_to="parents/photos/", null=True, blank=True)
    address = models.CharField(max_length=500, blank=True)
    # Only stored when the family supplied it with consent; see SRS §4.3/§10.2.
    location = gis.PointField(null=True, blank=True, srid=4326, geography=True)
    preferred_language = models.CharField(max_length=5, default="ne")
    accessibility_needs = models.TextField(blank=True)
    assistance_notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.full_name


class ParentFamily(DateTimeStamp):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"

    parent = models.ForeignKey(Parent, on_delete=models.CASCADE, related_name="family_links")
    family = models.ForeignKey(
        "families.Family", on_delete=models.CASCADE, related_name="parent_links"
    )
    relationship = models.CharField(max_length=50, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["parent", "family"], name="parentfamily_uniq")
        ]
        indexes = [models.Index(fields=["family", "status"], name="parentfamily_family_status")]

    def __str__(self):
        return f"ParentFamily {self.pk}"


class ParentUserAccess(DateTimeStamp):
    """Explicit, independently-configurable access of a parent's own login.

    Parents never get financial or approval rights by default (SRS §2.2, §12.7):
    every flag starts False and is granted by an authorized family member.
    """

    parent = models.ForeignKey(Parent, on_delete=models.CASCADE, related_name="user_access")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="parent_access"
    )
    access_type = models.CharField(max_length=20, default="self")
    can_request_services = models.BooleanField(default=False)
    can_view_tasks = models.BooleanField(default=True)
    can_confirm_arrival = models.BooleanField(default=True)
    can_confirm_completion = models.BooleanField(default=True)
    can_approve_quotations = models.BooleanField(default=False)
    can_make_payments = models.BooleanField(default=False)
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["parent", "user"],
                condition=models.Q(revoked_at__isnull=True),
                name="parentaccess_active_uniq",
            )
        ]

    @property
    def is_active(self):
        return self.revoked_at is None

    def __str__(self):
        return f"ParentUserAccess {self.pk}"


class EmergencyContact(DateTimeStamp):
    parent = models.ForeignKey(Parent, on_delete=models.CASCADE, related_name="emergency_contacts")
    name = models.CharField(max_length=150)
    relationship = models.CharField(max_length=50, blank=True)
    phone_number = models.CharField(max_length=20)
    priority = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ("priority", "id")

    def __str__(self):
        return f"EmergencyContact {self.pk}"
