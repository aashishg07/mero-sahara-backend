from django.conf import settings
from django.db import models


class FamilyInvitation(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"
        REVOKED = "revoked", "Revoked"
        EXPIRED = "expired", "Expired"

    family = models.ForeignKey(
        "families.Family", on_delete=models.CASCADE, related_name="invitations"
    )
    invited_email = models.EmailField(blank=True)
    invited_phone = models.CharField(max_length=20, blank=True)
    # SHA-256 of the token; the raw token is shown/sent once and never stored.
    token_hash = models.CharField(max_length=64, unique=True)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    assigned_role = models.CharField(max_length=20)
    permission_overrides = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    responded_at = models.DateTimeField(null=True, blank=True)
    send_count = models.PositiveSmallIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(invited_email="") | ~models.Q(invited_phone=""),
                name="invitation_has_target",
            ),
            models.UniqueConstraint(
                fields=["family", "invited_email"],
                condition=models.Q(status="pending") & ~models.Q(invited_email=""),
                name="invitation_one_pending_per_email",
            ),
        ]
        indexes = [
            models.Index(fields=["invited_email", "status"], name="invitation_email_status"),
            models.Index(fields=["invited_phone", "status"], name="invitation_phone_status"),
        ]

    def __str__(self):
        return f"FamilyInvitation {self.pk}"
