from django.conf import settings
from django.db import models

from common.utils import DateTimeStamp


class Family(DateTimeStamp):
    name = models.CharField(max_length=150)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="owned_families"
    )

    class Meta:
        ordering = ("-created_at",)
        verbose_name_plural = "families"

    def __str__(self):
        return self.name


class FamilyMembership(DateTimeStamp):
    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        ADMINISTRATOR = "administrator", "Administrator"
        REQUEST_MANAGER = "request_manager", "Request Manager"
        VIEWER = "viewer", "Viewer"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        REMOVED = "removed", "Removed"

    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="family_memberships"
    )
    role = models.CharField(max_length=20, choices=Role.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    joined_at = models.DateTimeField(auto_now_add=True)
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["family", "user"], name="familymembership_uniq"),
            # exactly one active owner per family
            models.UniqueConstraint(
                fields=["family"],
                condition=models.Q(role="owner", status="active"),
                name="family_single_active_owner",
            ),
        ]
        indexes = [models.Index(fields=["user", "status"], name="famember_user_status")]

    def __str__(self):
        return f"{self.user_id}@{self.family_id} ({self.role})"


class FamilyPermission(models.Model):
    """Per-member override of the role's default for one permission code.

    Authorization is permission-based, not role-name-based (SRS §4.2): the role
    only supplies defaults; a row here wins over the default.
    """

    membership = models.ForeignKey(
        FamilyMembership, on_delete=models.CASCADE, related_name="permission_overrides"
    )
    permission_code = models.CharField(max_length=50)
    is_allowed = models.BooleanField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["membership", "permission_code"], name="familypermission_uniq"
            )
        ]

    def __str__(self):
        return f"FamilyPermission {self.pk}"
