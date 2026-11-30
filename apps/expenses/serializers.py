from rest_framework import serializers

from .models import Expense, ExpenseCategory


class ExpenseCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ExpenseCategory
        fields = ("id", "name", "description", "is_active")


class ExpenseSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    receipt_url = serializers.SerializerMethodField()

    class Meta:
        model = Expense
        fields = (
            "id",
            "task",
            "assistant",
            "category",
            "category_name",
            "description",
            "amount",
            "currency",
            "receipt_url",
            "approval_status",
            "reviewed_at",
            "rejection_reason",
            "review_notes",
            "created_at",
        )

    def get_receipt_url(self, obj):
        return obj.receipt_file.url if obj.receipt_file else None


class ExpenseSubmitSerializer(serializers.Serializer):
    category = serializers.IntegerField()
    description = serializers.CharField(max_length=300)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    receipt = serializers.FileField(required=False)

    def validate_receipt(self, f):
        import filetype

        if f.size > 8 * 1024 * 1024:
            raise serializers.ValidationError("File too large (max 8 MB)")
        kind = filetype.guess(f.read(262))
        f.seek(0)
        if kind is None or kind.mime not in {"image/jpeg", "image/png", "application/pdf"}:
            raise serializers.ValidationError("Only JPEG, PNG or PDF files are accepted")
        return f


class ReviewSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")
