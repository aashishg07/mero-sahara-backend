from rest_framework import serializers

from .models import SupportMessage, SupportTicket, TicketEvent


class MessageSerializer(serializers.ModelSerializer):
    sender_name = serializers.CharField(source="sender.account.full_name", read_only=True)
    attachment_url = serializers.SerializerMethodField()

    class Meta:
        model = SupportMessage
        fields = (
            "id",
            "sender",
            "sender_name",
            "message",
            "attachment_url",
            "is_internal",
            "created_at",
        )

    def get_attachment_url(self, obj):
        return obj.attachment.url if obj.attachment else None


class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = TicketEvent
        fields = ("id", "event", "detail", "actor", "created_at")


class TicketSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source="created_by.account.full_name", read_only=True)

    class Meta:
        model = SupportTicket
        fields = (
            "id",
            "created_by",
            "created_by_name",
            "parent",
            "task",
            "category",
            "subject",
            "description",
            "priority",
            "status",
            "assigned_to",
            "resolved_at",
            "created_at",
            "updated_at",
        )


class TicketCreateSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=SupportTicket.Category.choices)
    subject = serializers.CharField(max_length=200)
    description = serializers.CharField()
    parent = serializers.IntegerField(required=False, allow_null=True)
    task = serializers.IntegerField(required=False, allow_null=True)
    priority = serializers.ChoiceField(choices=SupportTicket.Priority.choices, default="normal")


class MessageCreateSerializer(serializers.Serializer):
    message = serializers.CharField()
    attachment = serializers.FileField(required=False)
    internal = serializers.BooleanField(default=False)

    def validate_attachment(self, f):
        import filetype

        if f.size > 8 * 1024 * 1024:
            raise serializers.ValidationError("File too large (max 8 MB)")
        kind = filetype.guess(f.read(262))
        f.seek(0)
        if kind is None or kind.mime not in {"image/jpeg", "image/png", "application/pdf"}:
            raise serializers.ValidationError("Only JPEG, PNG or PDF files are accepted")
        return f


class StaffUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=SupportTicket.Status.choices, required=False)
    priority = serializers.ChoiceField(choices=SupportTicket.Priority.choices, required=False)
    assigned_to = serializers.IntegerField(required=False, allow_null=True)
    assign_to_me = serializers.BooleanField(required=False, default=False)
