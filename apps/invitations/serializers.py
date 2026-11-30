from rest_framework import serializers

from .models import FamilyInvitation


class InvitationSerializer(serializers.ModelSerializer):
    family_name = serializers.CharField(source="family.name", read_only=True)
    invited_by_name = serializers.CharField(source="invited_by.account.full_name", read_only=True)

    class Meta:
        model = FamilyInvitation
        fields = (
            "id",
            "family",
            "family_name",
            "invited_email",
            "invited_phone",
            "assigned_role",
            "permission_overrides",
            "status",
            "expires_at",
            "accepted_at",
            "invited_by",
            "invited_by_name",
            "send_count",
            "created_at",
        )
        read_only_fields = fields


class InviteCreateSerializer(serializers.Serializer):
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    phone_number = serializers.CharField(
        max_length=25, required=False, allow_blank=True, default=""
    )
    role = serializers.ChoiceField(choices=["administrator", "request_manager", "viewer"])
    permissions = serializers.DictField(
        child=serializers.BooleanField(), required=False, default=dict
    )


class TokenSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=200)
