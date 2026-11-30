from rest_framework import serializers

from .models import WorkBreak, WorkingHoursAdjustment, WorkingHoursApproval, WorkSession


class BreakSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkBreak
        fields = ("id", "started_at", "ended_at", "reason")


class SessionSerializer(serializers.ModelSerializer):
    breaks = BreakSerializer(many=True, read_only=True)
    net_seconds = serializers.SerializerMethodField()

    class Meta:
        model = WorkSession
        fields = (
            "id",
            "task",
            "started_at",
            "ended_at",
            "status",
            "calculated_duration",
            "net_seconds",
            "breaks",
        )

    def get_net_seconds(self, obj):
        from .usecases import net_seconds

        return net_seconds(obj)


class AdjustmentSerializer(serializers.ModelSerializer):
    adjusted_by_name = serializers.CharField(
        source="adjusted_by.account.full_name", read_only=True, default=None
    )

    class Meta:
        model = WorkingHoursAdjustment
        fields = (
            "id",
            "previous_hours",
            "new_hours",
            "reason",
            "adjusted_by",
            "adjusted_by_name",
            "after_approval",
            "created_at",
        )


class ApprovalSerializer(serializers.ModelSerializer):
    adjustments = AdjustmentSerializer(many=True, read_only=True)

    class Meta:
        model = WorkingHoursApproval
        fields = (
            "id",
            "task",
            "submitted_hours",
            "calculated_hours",
            "approved_hours",
            "status",
            "reviewed_by",
            "reviewed_at",
            "adjustment_reason",
            "confirmed_by",
            "confirmed_at",
            "confirmation_comment",
            "assistant_note",
            "adjustments",
            "created_at",
        )


class SubmitHoursSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class ConfirmHoursSerializer(serializers.Serializer):
    confirm = serializers.BooleanField(default=True)
    comment = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class ApproveHoursSerializer(serializers.Serializer):
    approved_hours = serializers.DecimalField(
        max_digits=6, decimal_places=2, required=False, min_value=0
    )
    reason = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class AdjustHoursSerializer(serializers.Serializer):
    new_hours = serializers.DecimalField(max_digits=6, decimal_places=2, min_value=0)
    reason = serializers.CharField(max_length=500)


class ReturnHoursSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class StartSessionSerializer(serializers.Serializer):
    latitude = serializers.FloatField(required=False, allow_null=True)
    longitude = serializers.FloatField(required=False, allow_null=True)


class BreakStartSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
