from rest_framework import serializers

from .models import AssistantPayout, Compensation, CompensationAdjustment


class AdjustmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompensationAdjustment
        fields = ("id", "previous_hours", "new_hours", "delta_amount", "reason", "created_at")


class CompensationSerializer(serializers.ModelSerializer):
    effective_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    paid_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    outstanding_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    adjustments = AdjustmentSerializer(many=True, read_only=True)
    assistant_name = serializers.CharField(
        source="assistant.user.account.full_name", read_only=True
    )
    service_name = serializers.CharField(source="task.service.name", read_only=True)

    class Meta:
        model = Compensation
        fields = (
            "id",
            "task",
            "service_name",
            "assistant",
            "assistant_name",
            "approved_hours",
            "hourly_rate",
            "total_amount",
            "effective_amount",
            "paid_amount",
            "outstanding_amount",
            "status",
            "approved_at",
            "payable_at",
            "adjustments",
        )


class PayoutSerializer(serializers.ModelSerializer):
    assistant_name = serializers.CharField(
        source="assistant.user.account.full_name", read_only=True
    )

    class Meta:
        model = AssistantPayout
        fields = (
            "id",
            "assistant",
            "assistant_name",
            "compensation",
            "amount",
            "payment_method",
            "transaction_reference",
            "payout_status",
            "paid_at",
            "notes",
            "created_at",
        )


class PayoutCreateSerializer(serializers.Serializer):
    compensation = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    payment_method = serializers.CharField(max_length=30)
    transaction_reference = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    notes = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    mark_paid = serializers.BooleanField(default=False)


class MarkPaidSerializer(serializers.Serializer):
    transaction_reference = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )


class CancelPayoutSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["cancelled", "failed"], default="cancelled")
    notes = serializers.CharField(required=False, allow_blank=True, default="")
