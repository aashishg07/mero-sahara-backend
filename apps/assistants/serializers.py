from rest_framework import serializers

from apps.services.models import ServiceArea, ServiceCategory
from common.utils.fields import SafeImageField

from .models import (
    Assistant,
    AssistantDocument,
    AssistantRate,
    AssistantSkill,
    AvailabilitySlot,
    VerificationEvent,
)


class SkillSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)

    class Meta:
        model = AssistantSkill
        fields = ("category", "category_name", "proficiency_level")


class SlotSerializer(serializers.ModelSerializer):
    class Meta:
        model = AvailabilitySlot
        fields = ("weekday", "start_time", "end_time")

    def validate(self, attrs):
        if attrs["start_time"] >= attrs["end_time"]:
            raise serializers.ValidationError("start_time must be before end_time")
        if not 0 <= attrs["weekday"] <= 6:
            raise serializers.ValidationError("weekday must be 0-6")
        return attrs


class DocumentSerializer(serializers.ModelSerializer):
    """Never exposes the file URL: identity documents are fetched through the
    audited download-url endpoints."""

    class Meta:
        model = AssistantDocument
        fields = (
            "id",
            "document_type",
            "verification_status",
            "rejection_reason",
            "reviewed_at",
            "created_at",
        )
        read_only_fields = fields


class DocumentUploadSerializer(serializers.Serializer):
    document_type = serializers.ChoiceField(choices=AssistantDocument.DocType.choices)
    file = serializers.FileField()

    ALLOWED = {"image/jpeg", "image/png", "application/pdf"}
    MAX_BYTES = 8 * 1024 * 1024

    def validate_file(self, f):
        import filetype

        if f.size > self.MAX_BYTES:
            raise serializers.ValidationError("File too large (max 8 MB)")
        head = f.read(262)
        f.seek(0)
        kind = filetype.guess(head)
        # Judge by content, not by the client-supplied name/Content-Type.
        if kind is None or kind.mime not in self.ALLOWED:
            raise serializers.ValidationError("Only JPEG, PNG or PDF files are accepted")
        return f


class AssistantRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = AssistantRate
        fields = ("id", "hourly_rate", "effective_from", "effective_until", "created_at")
        read_only_fields = ("id", "effective_until", "created_at")
        extra_kwargs = {"effective_from": {"required": False}}


class AssistantSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="user.account.full_name", read_only=True)
    phone_number = serializers.CharField(source="user.account.phone_number", read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    profile_photo = SafeImageField(required=False, allow_null=True)
    skills = SkillSerializer(many=True, read_only=True)
    slots = SlotSerializer(many=True, read_only=True)
    service_areas = serializers.PrimaryKeyRelatedField(
        many=True, queryset=ServiceArea.objects.all(), required=False
    )
    latitude = serializers.SerializerMethodField()
    longitude = serializers.SerializerMethodField()
    missing_for_submission = serializers.SerializerMethodField()
    specialty_tags = serializers.SerializerMethodField()

    class Meta:
        model = Assistant
        fields = (
            "id",
            "user",
            "full_name",
            "phone_number",
            "email",
            "verification_status",
            "availability_status",
            "bio",
            "qualifications",
            "years_of_experience",
            "specialties",
            "specialty_tags",
            "address",
            "latitude",
            "longitude",
            "service_areas",
            "profile_photo",
            "emergency_contact_name",
            "emergency_contact_phone",
            "emergency_contact_relationship",
            "payout_method",
            "payout_account_name",
            "payout_account_number",
            "payout_bank_name",
            "skills",
            "slots",
            "status_note",
            "missing_for_submission",
            "submitted_at",
            "verified_at",
            "created_at",
        )
        read_only_fields = (
            "id",
            "user",
            "verification_status",
            "availability_status",
            "status_note",
            "submitted_at",
            "verified_at",
            "created_at",
        )

    def get_latitude(self, obj):
        return obj.location.y if obj.location else None

    def get_longitude(self, obj):
        return obj.location.x if obj.location else None

    def get_specialty_tags(self, obj):
        from .tags import tag_list

        return tag_list(obj.specialties)

    def get_missing_for_submission(self, obj):
        from .usecases import readiness_problems

        return (
            readiness_problems(obj)
            if obj.verification_status in ("draft", "additional_info_required")
            else []
        )


class SpecialtiesField(serializers.Field):
    """Accepts "a, b, c" or ["a", "b"]; yields the normalized comma-separated text."""

    def to_internal_value(self, data):
        from .tags import normalize_tags

        if not isinstance(data, (str, list)):
            raise serializers.ValidationError("Send a comma-separated string or a list of strings")
        return normalize_tags(data)

    def to_representation(self, value):
        return value


class ProfileUpdateSerializer(serializers.Serializer):
    bio = serializers.CharField(required=False, allow_blank=True)
    qualifications = serializers.CharField(required=False, allow_blank=True, max_length=3000)
    years_of_experience = serializers.IntegerField(
        required=False, allow_null=True, min_value=0, max_value=70
    )
    specialties = SpecialtiesField(required=False)
    address = serializers.CharField(max_length=500, required=False, allow_blank=True)
    latitude = serializers.FloatField(required=False, allow_null=True)
    longitude = serializers.FloatField(required=False, allow_null=True)
    service_areas = serializers.PrimaryKeyRelatedField(
        many=True, queryset=ServiceArea.objects.filter(is_active=True), required=False
    )
    skills = serializers.ListField(child=serializers.DictField(), required=False)
    profile_photo = SafeImageField(required=False, allow_null=True)
    emergency_contact_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    emergency_contact_phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    emergency_contact_relationship = serializers.CharField(
        max_length=50, required=False, allow_blank=True
    )
    payout_method = serializers.CharField(max_length=30, required=False, allow_blank=True)
    payout_account_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    payout_account_number = serializers.CharField(max_length=60, required=False, allow_blank=True)
    payout_bank_name = serializers.CharField(max_length=100, required=False, allow_blank=True)

    def validate_skills(self, value):
        out = []
        for item in value:
            try:
                cat = ServiceCategory.objects.get(pk=item["category"], is_active=True)
                level = int(item.get("proficiency_level", 1))
            except (KeyError, ValueError, ServiceCategory.DoesNotExist):
                raise serializers.ValidationError(
                    "Each skill needs a valid active category"
                ) from None
            if not 1 <= level <= 5:
                raise serializers.ValidationError("proficiency_level must be 1-5")
            out.append((cat, level))
        return out


class AvailabilityUpdateSerializer(serializers.Serializer):
    status = serializers.CharField(required=False)
    slots = SlotSerializer(many=True, required=False)


class VerificationEventSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(
        source="actor.account.full_name", read_only=True, default=None
    )

    class Meta:
        model = VerificationEvent
        fields = ("id", "from_status", "to_status", "actor_name", "note", "created_at")


class VerifyDecisionSerializer(serializers.Serializer):
    decision = serializers.CharField()
    note = serializers.CharField(required=False, allow_blank=True, default="")


class DocumentReviewSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["approved", "rejected"])
    rejection_reason = serializers.CharField(required=False, allow_blank=True, default="")
