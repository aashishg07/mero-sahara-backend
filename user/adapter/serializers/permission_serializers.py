"""
Permission Management Serializers
Serializers for permission CRUD using DataclassSerializer
"""

from rest_framework_dataclasses.serializers import DataclassSerializer

from user.domain.entity.permission_entity import PermissionEntity, PermissionUpdateEntity


class PermissionSerializer(DataclassSerializer):
    """
    Serializer for permission data.

    Uses PermissionEntity for consistent Clean Architecture.
    Validation happens in entity layer (PermissionEntity.__post_init__).
    """

    class Meta:
        dataclass = PermissionEntity
        fields = ["id", "code", "description"]
        read_only_fields = ["id"]


class PermissionCreateSerializer(DataclassSerializer):
    """
    Serializer for creating a permission.

    Business rules validated by PermissionEntity:
    - Code format: 'module.action'
    - Description cannot be empty
    """

    class Meta:
        dataclass = PermissionEntity
        fields = ["code", "description"]


class PermissionUpdateSerializer(DataclassSerializer):
    """
    Serializer for updating a permission.

    Only description can be updated (code is immutable as it's the identifier).
    """

    class Meta:
        dataclass = PermissionUpdateEntity
        fields = ["description"]
