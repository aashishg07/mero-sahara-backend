from rest_framework import serializers

from .models import Invoice, InvoiceLineItem


class LineItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceLineItem
        fields = ("id", "description", "quantity", "unit_price", "amount", "item_type")


class InvoiceSerializer(serializers.ModelSerializer):
    line_items = LineItemSerializer(many=True, read_only=True)
    balance_due = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    parent_name = serializers.CharField(source="parent.full_name", read_only=True)
    customer_name = serializers.CharField(source="customer.account.full_name", read_only=True)

    class Meta:
        model = Invoice
        fields = (
            "id",
            "invoice_number",
            "task",
            "family",
            "customer",
            "customer_name",
            "parent",
            "parent_name",
            "approved_hours",
            "hourly_service_rate",
            "service_amount",
            "additional_amount",
            "expense_amount",
            "tax_rate_percent",
            "tax_amount",
            "total_amount",
            "amount_paid",
            "balance_due",
            "currency",
            "quoted_total",
            "exceeds_quotation",
            "status",
            "issued_at",
            "due_at",
            "paid_at",
            "line_items",
        )
