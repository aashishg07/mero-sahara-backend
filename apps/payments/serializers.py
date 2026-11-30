from rest_framework import serializers

from .models import Payment, Refund


class PaymentSerializer(serializers.ModelSerializer):
    invoice_number = serializers.CharField(source="invoice.invoice_number", read_only=True)

    class Meta:
        model = Payment
        fields = (
            "id",
            "invoice",
            "invoice_number",
            "customer",
            "amount",
            "payment_method",
            "provider",
            "provider_reference",
            "provider_transaction_id",
            "status",
            "provider_data",
            "failure_reason",
            "paid_at",
            "verified_at",
            "created_at",
        )


class InitiateSerializer(serializers.Serializer):
    invoice = serializers.IntegerField()
    provider = serializers.CharField(max_length=30)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, min_value=0)
    payment_method = serializers.CharField(
        max_length=30, required=False, allow_blank=True, default=""
    )
    idempotency_key = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )


class VerifySerializer(serializers.Serializer):
    payment = serializers.IntegerField()


class RefundRequestSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, min_value=0)
    reason = serializers.CharField(max_length=500)


class RefundSerializer(serializers.ModelSerializer):
    class Meta:
        model = Refund
        fields = (
            "id",
            "payment",
            "amount",
            "reason",
            "status",
            "processed_at",
            "provider_refund_id",
            "decision_note",
            "created_at",
        )


class ConfirmSerializer(serializers.Serializer):
    confirm = serializers.BooleanField(default=True)
    transaction_reference = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class RefundDecisionSerializer(serializers.Serializer):
    approve = serializers.BooleanField()
    note = serializers.CharField(required=False, allow_blank=True, default="")
    provider_refund_id = serializers.CharField(required=False, allow_blank=True, default="")
