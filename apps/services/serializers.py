from rest_framework import serializers

from .models import PlatformConfig, Service, ServiceArea, ServiceCategory, ServiceRate


class ServiceAreaSerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceArea
        fields = ("id", "name", "city", "is_active")


class ServiceCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceCategory
        fields = ("id", "name", "name_ne", "description", "sort_order", "is_active")


class ServiceSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    current_hourly_rate = serializers.SerializerMethodField()

    class Meta:
        model = Service
        fields = (
            "id",
            "category",
            "category_name",
            "name",
            "name_ne",
            "description",
            "minimum_duration_minutes",
            "specialty_tags",
            "is_active",
            "current_hourly_rate",
        )

    def validate_specialty_tags(self, value):
        from apps.assistants.tags import normalize_tags

        return normalize_tags(value)

    def get_current_hourly_rate(self, obj):
        rate = obj.rate_at()
        return str(rate) if rate is not None else None


class ServiceRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceRate
        fields = ("id", "hourly_rate", "effective_from", "effective_until", "created_at")
        read_only_fields = ("id", "effective_until", "created_at")
        extra_kwargs = {"effective_from": {"required": False}}

    def validate_hourly_rate(self, value):
        if value <= 0:
            raise serializers.ValidationError("Rate must be positive")
        return value


class PlatformConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = PlatformConfig
        exclude = ("id", "updated_by")
        read_only_fields = ("updated_at", "currency")
