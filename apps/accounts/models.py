from django.conf import settings
from django.contrib.auth.models import User
from django.db import models

from common.utils import DateTimeStamp

from .roles import STAFF_PERMISSIONS


class AccountProfile(DateTimeStamp):
    """Mero Sahara identity attached to the framework's auth User.

    The template's `django.contrib.auth.User` + Group RBAC is kept (so the
    existing JWT/role machinery keeps working); this row adds what the SRS needs
    on top: the kind of account, a unique verified phone number, language.
    """

    class UserType(models.TextChoices):
        CUSTOMER = "customer", "Customer / family member"
        PARENT = "parent", "Parent"
        ASSISTANT = "assistant", "Assistant"
        ADMIN = "admin", "Administrator"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="account")
    user_type = models.CharField(max_length=20, choices=UserType.choices, db_index=True)
    full_name = models.CharField(max_length=200)
    phone_number = models.CharField(
        max_length=20, unique=True, null=True, blank=True, help_text="E.164, e.g. +9779800000000"
    )
    is_phone_verified = models.BooleanField(default=False)
    is_email_verified = models.BooleanField(default=False)
    preferred_language = models.CharField(
        max_length=5, choices=[("en", "English"), ("ne", "Nepali")], default="en"
    )
    timezone = models.CharField(max_length=64, default="Asia/Kathmandu")
    profile_photo = models.ImageField(upload_to="accounts/photos/", null=True, blank=True)
    deactivated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        permissions = [(code, desc) for code, desc in STAFF_PERMISSIONS.items()]

    @property
    def is_verified(self) -> bool:
        return self.is_phone_verified or self.is_email_verified

    def __str__(self):
        return f"{self.full_name} ({self.user_type})"


class OTPCode(models.Model):
    """One-time code. Only a keyed hash of the code is stored."""

    class Purpose(models.TextChoices):
        VERIFY = "verify", "Verify phone/email"
        LOGIN = "login", "Login"
        PASSWORD_RESET = "password_reset", "Password reset"

    class Channel(models.TextChoices):
        SMS = "sms", "SMS"
        EMAIL = "email", "Email"

    target = models.CharField(max_length=254, db_index=True)  # normalized phone or lower-case email
    channel = models.CharField(max_length=10, choices=Channel.choices)
    purpose = models.CharField(max_length=20, choices=Purpose.choices)
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["target", "purpose", "-created_at"], name="otp_lookup_idx")]

    def __str__(self):
        return f"OTPCode {self.pk}"


class DeviceSession(models.Model):
    """One row per issued refresh token, so users can list and revoke devices."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sessions"
    )
    jti = models.CharField(max_length=64, unique=True)
    device_name = models.CharField(max_length=150, blank=True)
    platform = models.CharField(max_length=30, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"DeviceSession {self.pk}"
