from rest_framework import serializers

from apps.assistants.serializers import SpecialtiesField

from .models import AccountProfile, DeviceSession, OTPCode


class RegisterSerializer(serializers.Serializer):
    user_type = serializers.ChoiceField(choices=["customer", "assistant"])
    full_name = serializers.CharField(max_length=200)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone_number = serializers.CharField(max_length=25, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, min_length=8, max_length=128)
    preferred_language = serializers.ChoiceField(choices=["en", "ne"], default="en")
    # Assistants only (required when user_type == "assistant"):
    qualifications = serializers.CharField(required=False, allow_blank=True, max_length=3000)
    years_of_experience = serializers.IntegerField(
        required=False, allow_null=True, min_value=0, max_value=70
    )
    specialties = SpecialtiesField(required=False)

    def validate(self, attrs):
        if attrs["user_type"] == "assistant":
            missing = {}
            if not (attrs.get("qualifications") or "").strip():
                missing["qualifications"] = ["Tell us about your qualifications and experience."]
            if not attrs.get("specialties"):
                missing["specialties"] = ["Add at least one specialty (e.g. hospital visits)."]
            if missing:
                raise serializers.ValidationError(missing)
        else:
            for f in ("qualifications", "years_of_experience", "specialties"):
                attrs.pop(f, None)
        return attrs


class LoginSerializer(serializers.Serializer):
    identifier = serializers.CharField(help_text="email, phone number or username")
    password = serializers.CharField(write_only=True)
    device_name = serializers.CharField(required=False, allow_blank=True, default="")
    platform = serializers.CharField(required=False, allow_blank=True, default="")


class OTPSendSerializer(serializers.Serializer):
    identifier = serializers.CharField()
    purpose = serializers.ChoiceField(choices=OTPCode.Purpose.choices, default="verify")


class OTPVerifySerializer(serializers.Serializer):
    identifier = serializers.CharField()
    code = serializers.CharField(max_length=10)
    purpose = serializers.ChoiceField(choices=OTPCode.Purpose.choices, default="verify")
    device_name = serializers.CharField(required=False, allow_blank=True, default="")
    platform = serializers.CharField(required=False, allow_blank=True, default="")


class PasswordResetRequestSerializer(serializers.Serializer):
    identifier = serializers.CharField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    identifier = serializers.CharField()
    code = serializers.CharField(max_length=10)
    new_password = serializers.CharField(write_only=True, min_length=8, max_length=128)


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True, min_length=8, max_length=128)


class ParentActivationSerializer(serializers.Serializer):
    identifier = serializers.CharField()
    code = serializers.CharField(max_length=10)
    password = serializers.CharField(write_only=True, required=False, min_length=8, max_length=128)


class DeactivateSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True)


class RefreshSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class AccountSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source="user_id", read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    is_staff_account = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = AccountProfile
        fields = (
            "id",
            "user_type",
            "full_name",
            "email",
            "phone_number",
            "is_phone_verified",
            "is_email_verified",
            "preferred_language",
            "timezone",
            "profile_photo",
            "is_staff_account",
            "permissions",
            "created_at",
        )
        read_only_fields = fields

    def get_is_staff_account(self, obj):
        return obj.user_type == AccountProfile.UserType.ADMIN

    def get_permissions(self, obj):
        """Admin dashboard permission codes (for hiding UI; never authoritative)."""
        if obj.user_type != AccountProfile.UserType.ADMIN:
            return []
        from .roles import STAFF_PERMISSIONS

        user = obj.user
        if user.is_superuser:
            return sorted(STAFF_PERMISSIONS)
        return sorted(c for c in STAFF_PERMISSIONS if user.has_perm(f"accounts.{c}"))


class ProfileUpdateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=200, required=False)
    preferred_language = serializers.ChoiceField(choices=["en", "ne"], required=False)
    email = serializers.EmailField(required=False)
    timezone = serializers.CharField(max_length=64, required=False)


class DeviceSessionSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeviceSession
        fields = ("id", "device_name", "platform", "ip_address", "created_at", "revoked_at")
        read_only_fields = fields
