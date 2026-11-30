from rest_framework import serializers

from . import types
from .models import DeviceToken, Notification, NotificationPreference


class NotificationSerializer(serializers.ModelSerializer):
    is_read = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = (
            "id",
            "title",
            "message",
            "notification_type",
            "related_object_type",
            "related_object_id",
            "is_read",
            "read_at",
            "created_at",
        )
        read_only_fields = fields

    def get_is_read(self, obj):
        return obj.read_at is not None


class PreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreference
        fields = ("notification_type", "push_enabled", "email_enabled", "sms_enabled")

    def validate_notification_type(self, value):
        if value not in types.ALL_TYPES:
            raise serializers.ValidationError("Unknown notification type")
        if value in types.ESSENTIAL:
            raise serializers.ValidationError("Essential notifications cannot be disabled")
        return value


class DeviceTokenSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeviceToken
        fields = ("token", "platform")
