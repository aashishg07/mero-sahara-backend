from rest_framework import serializers

from .models import EMERGENCY_DISCLAIMER, EmergencyIncident, EmergencyIncidentAction


class ActionSerializer(serializers.ModelSerializer):
    performed_by_name = serializers.CharField(
        source="performed_by.account.full_name", read_only=True, default=None
    )

    class Meta:
        model = EmergencyIncidentAction
        fields = (
            "id",
            "action_type",
            "description",
            "performed_by",
            "performed_by_name",
            "created_at",
        )


class IncidentSerializer(serializers.ModelSerializer):
    parent_name = serializers.CharField(source="parent.full_name", read_only=True)
    reporter_name = serializers.CharField(source="reporter.account.full_name", read_only=True)
    latitude = serializers.SerializerMethodField()
    longitude = serializers.SerializerMethodField()
    actions = ActionSerializer(many=True, read_only=True)
    disclaimer = serializers.SerializerMethodField()

    class Meta:
        model = EmergencyIncident
        fields = (
            "id",
            "reporter",
            "reporter_name",
            "parent",
            "parent_name",
            "task",
            "category",
            "description",
            "latitude",
            "longitude",
            "status",
            "acknowledged_at",
            "resolved_at",
            "actions",
            "disclaimer",
            "created_at",
        )

    def get_latitude(self, obj):
        return obj.location.y if obj.location else None

    def get_longitude(self, obj):
        return obj.location.x if obj.location else None

    def get_disclaimer(self, obj):
        return EMERGENCY_DISCLAIMER


class ReportSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=EmergencyIncident.Category.choices)
    description = serializers.CharField()
    parent = serializers.IntegerField(required=False)
    task = serializers.IntegerField(required=False, allow_null=True)
    latitude = serializers.FloatField(required=False, allow_null=True)
    longitude = serializers.FloatField(required=False, allow_null=True)
    attachment = serializers.FileField(required=False)

    def validate_attachment(self, f):
        import filetype

        if f.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("File too large (max 10 MB)")
        kind = filetype.guess(f.read(262))
        f.seek(0)
        if kind is None or kind.mime not in {"image/jpeg", "image/png", "application/pdf"}:
            raise serializers.ValidationError("Only JPEG, PNG or PDF files are accepted")
        return f


class ActionCreateSerializer(serializers.Serializer):
    action_type = serializers.ChoiceField(choices=EmergencyIncidentAction.ActionType.choices)
    description = serializers.CharField(required=False, allow_blank=True, default="")
