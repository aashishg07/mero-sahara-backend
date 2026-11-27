"""
Role Management Serializers
Serializers for role CRUD using DataclassSerializer
"""

from rest_framework import serializers
from rest_framework_dataclasses.serializers import DataclassSerializer

from user.domain.entity.permission_entity import (
    RoleEntity,
    RoleUpdateEntity,
    RoleWithPermissionsEntity,
)


class RoleSerializer(DataclassSerializer):
    """
    Serializer for role data.

    Uses RoleEntity for consistent Clean Architecture.
    Validation happens in entity layer (RoleEntity.__post_init__).
    """

    class Meta:
        dataclass = RoleWithPermissionsEntity
        fields = ["id", "name", "description", "permission_codes"]
        read_only_fields = ["id"]


class RoleCreateSerializer(DataclassSerializer):
    """
    Serializer for creating a role.

    Business rules validated by RoleEntity:
    - Name cannot be empty
    - Cannot use reserved names (superuser, admin, system)
    """

    class Meta:
        dataclass = RoleEntity
        fields = ["name", "description"]


class RoleCreateResponseSerializer(DataclassSerializer):
    """
    Serializer for role creation response.

    Create does not include permissions because they are assigned separately.
    """

    class Meta:
        dataclass = RoleEntity
        fields = ["id", "name", "description"]
        read_only_fields = ["id"]


class RoleUpdateSerializer(DataclassSerializer):
    """
    Serializer for updating a role's name and/or description.

    Both fields are optional — a PATCH omitting `name` keeps the current
    name, matching pickDirtyFields on the client (see RoleForm.tsx).
    """

    class Meta:
        dataclass = RoleUpdateEntity
        fields = ["name", "description"]


class RolePermissionAssignSerializer(serializers.Serializer):
    """
    Serializer for assigning multiple permissions to a role.
    """

    permission_codes = serializers.ListField(
        child=serializers.CharField(),
        required=True,
        allow_empty=True,
        help_text="List of permission codes to assign to the role",
    )


class AssignRoleSerializer(serializers.Serializer):
    """
    Serializer for assigning/removing role to/from user.

    Uses plain Serializer as it's a simple command DTO,
    not a domain entity.
    """

    user_id = serializers.IntegerField(required=True, help_text="ID of the user")
    role_id = serializers.IntegerField(required=True, help_text="ID of the role")
    scope_type = serializers.CharField(
        required=False,
        default="global",
        help_text="'global' (default) or a key of settings.RBAC_SCOPE_MODELS, e.g. 'organization'.",
    )
    scope_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="The scope_type entity's id; omit or null for a global role.",
    )
