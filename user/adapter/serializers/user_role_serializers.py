"""
UserRole Serializers
Serializers for scoped role assignment using DataclassSerializer

`scope_type` is "global" or a key of settings.RBAC_SCOPE_MODELS; `scope_id` is
that entity's plain id, null only when scope_type is "global".
"""

from rest_framework import serializers
from rest_framework_dataclasses.serializers import DataclassSerializer

from user.domain.entity.permission_entity import UserRoleEntity


class UserRoleSerializer(DataclassSerializer):
    """
    Serializer for reading UserRole data.

    Uses domain entity for consistent architecture.
    """

    class Meta:
        dataclass = UserRoleEntity
        fields = ["id", "user_id", "role_id", "scope_type", "scope_id", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class UserRoleAssignSerializer(DataclassSerializer):
    """
    Serializer for assigning a role to a user at a scope.

    Business rules live in UserRoleUseCase, not here. Note a user holds one
    role: assigning a different one replaces it rather than adding.
    """

    class Meta:
        dataclass = UserRoleEntity
        fields = ["user_id", "role_id", "scope_type", "scope_id"]


class UserRoleRemoveSerializer(serializers.Serializer):
    """
    Serializer for removing a role from a user at a scope.

    Uses plain Serializer as it's a simple command DTO.
    """

    user_id = serializers.IntegerField(required=True, help_text="ID of the user")
    role_id = serializers.IntegerField(required=True, help_text="ID of the role to remove")
    scope_type = serializers.CharField(required=False, default="global")
    scope_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="The scope_type entity's id the role was assigned at (null for global)",
    )


class UserRoleScopeQuerySerializer(serializers.Serializer):
    """
    Serializer for querying roles at a scope.

    Uses plain Serializer as it's a simple query DTO.
    """

    scope_type = serializers.CharField(required=False, default="global")
    scope_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="The scope_type entity's id to query (omit or null for global)",
    )


class ScopeUserSerializer(serializers.Serializer):
    """
    Serializer for users with roles at a scope (read-only).

    Simple DTO for displaying scope membership.
    """

    user_id = serializers.IntegerField(read_only=True)
    role_id = serializers.IntegerField(read_only=True)
    scope_type = serializers.CharField(read_only=True)
    scope_id = serializers.IntegerField(read_only=True, allow_null=True)
    created_at = serializers.CharField(read_only=True)
    updated_at = serializers.CharField(read_only=True)
