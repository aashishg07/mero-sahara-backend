from rest_framework import serializers

from common.drf import IsoDateField, IsoDateModelSerializer
from common.utils.fields import SafeImageField

from .models import EmergencyContact, Parent, ParentUserAccess

ACCESS_FLAGS = (
    "can_request_services",
    "can_view_tasks",
    "can_confirm_arrival",
    "can_confirm_completion",
    "can_approve_quotations",
    "can_make_payments",
)


class EmergencyContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmergencyContact
        fields = ("id", "name", "relationship", "phone_number", "priority")


class ParentSerializer(IsoDateModelSerializer):
    profile_photo = SafeImageField(required=False, allow_null=True)
    latitude = serializers.SerializerMethodField()
    longitude = serializers.SerializerMethodField()
    my_permissions = serializers.SerializerMethodField()
    emergency_contacts = EmergencyContactSerializer(many=True, read_only=True)

    class Meta:
        model = Parent
        fields = (
            "id",
            "full_name",
            "date_of_birth",
            "gender",
            "phone_number",
            "email",
            "profile_photo",
            "address",
            "latitude",
            "longitude",
            "preferred_language",
            "accessibility_needs",
            "assistance_notes",
            "is_active",
            "emergency_contacts",
            "my_permissions",
            "created_at",
        )
        read_only_fields = ("id", "is_active", "created_at")

    def get_latitude(self, obj):
        return obj.location.y if obj.location else None

    def get_longitude(self, obj):
        return obj.location.x if obj.location else None

    def get_my_permissions(self, obj):
        from .access import parent_permissions

        request = self.context.get("request")
        return sorted(parent_permissions(request.user, obj.pk)) if request else []


class ParentWriteSerializer(serializers.Serializer):
    family_id = serializers.IntegerField(required=False)
    relationship = serializers.CharField(
        max_length=50, required=False, allow_blank=True, default=""
    )
    full_name = serializers.CharField(max_length=200)
    date_of_birth = IsoDateField(required=False, allow_null=True)
    gender = serializers.ChoiceField(
        choices=["male", "female", "other"], required=False, allow_blank=True
    )
    phone_number = serializers.CharField(max_length=20, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    profile_photo = SafeImageField(required=False, allow_null=True)
    address = serializers.CharField(max_length=500, required=False, allow_blank=True)
    latitude = serializers.FloatField(required=False, allow_null=True)
    longitude = serializers.FloatField(required=False, allow_null=True)
    clear_location = serializers.BooleanField(required=False, default=False)
    preferred_language = serializers.ChoiceField(choices=["en", "ne"], required=False)
    accessibility_needs = serializers.CharField(required=False, allow_blank=True)
    assistance_notes = serializers.CharField(required=False, allow_blank=True)


class ParentAccessSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="user.account.full_name", read_only=True)
    phone_number = serializers.CharField(source="user.account.phone_number", read_only=True)
    is_activated = serializers.BooleanField(source="user.account.is_phone_verified", read_only=True)

    class Meta:
        model = ParentUserAccess
        fields = (
            "id",
            "user",
            "full_name",
            "phone_number",
            "is_activated",
            *ACCESS_FLAGS,
            "created_at",
            "revoked_at",
        )
        read_only_fields = ("id", "user", "created_at", "revoked_at")


class GrantAccessSerializer(serializers.Serializer):
    phone_number = serializers.CharField(max_length=25)
    full_name = serializers.CharField(max_length=200, required=False, allow_blank=True)
    can_request_services = serializers.BooleanField(default=False)
    can_view_tasks = serializers.BooleanField(default=True)
    can_confirm_arrival = serializers.BooleanField(default=True)
    can_confirm_completion = serializers.BooleanField(default=True)
    can_approve_quotations = serializers.BooleanField(default=False)
    can_make_payments = serializers.BooleanField(default=False)


class UpdateAccessSerializer(serializers.Serializer):
    can_request_services = serializers.BooleanField(required=False)
    can_view_tasks = serializers.BooleanField(required=False)
    can_confirm_arrival = serializers.BooleanField(required=False)
    can_confirm_completion = serializers.BooleanField(required=False)
    can_approve_quotations = serializers.BooleanField(required=False)
    can_make_payments = serializers.BooleanField(required=False)


class LinkFamilySerializer(serializers.Serializer):
    family_id = serializers.IntegerField()
    relationship = serializers.CharField(
        max_length=50, required=False, allow_blank=True, default=""
    )
