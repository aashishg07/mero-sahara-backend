from rest_framework import serializers

from . import permissions as perms
from .models import Family, FamilyMembership


class FamilySerializer(serializers.ModelSerializer):
    my_role = serializers.SerializerMethodField()
    my_permissions = serializers.SerializerMethodField()
    member_count = serializers.IntegerField(read_only=True, default=None)

    class Meta:
        model = Family
        fields = ("id", "name", "owner", "my_role", "my_permissions", "member_count", "created_at")
        read_only_fields = ("id", "owner", "created_at")

    def _membership(self, obj):
        cache = self.context.setdefault("_m_cache", {})
        if obj.pk not in cache:
            user = self.context["request"].user
            cache[obj.pk] = perms.active_membership(user, obj.pk)
        return cache[obj.pk]

    def get_my_role(self, obj):
        m = self._membership(obj)
        return m.role if m else None

    def get_my_permissions(self, obj):
        m = self._membership(obj)
        return sorted(perms.membership_permissions(m)) if m else []


class MemberSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(read_only=True)
    full_name = serializers.CharField(source="user.account.full_name", read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    phone_number = serializers.CharField(source="user.account.phone_number", read_only=True)
    permissions = serializers.SerializerMethodField()
    overrides = serializers.SerializerMethodField()

    class Meta:
        model = FamilyMembership
        fields = (
            "id",
            "user_id",
            "full_name",
            "email",
            "phone_number",
            "role",
            "status",
            "permissions",
            "overrides",
            "joined_at",
        )

    def get_permissions(self, obj):
        return sorted(perms.membership_permissions(obj))

    def get_overrides(self, obj):
        return {o.permission_code: o.is_allowed for o in obj.permission_overrides.all()}


class MemberUpdateSerializer(serializers.Serializer):
    role = serializers.ChoiceField(
        choices=["administrator", "request_manager", "viewer"], required=False
    )
    permissions = serializers.DictField(
        child=serializers.BooleanField(allow_null=True),
        required=False,
        help_text="{code: true|false|null}; null clears the override back to the role default",
    )
