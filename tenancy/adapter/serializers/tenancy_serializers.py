"""DTOs for the organization/project endpoints. Ordinary AutoField ids."""

from rest_framework import serializers


class OrganizationSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)
    created_at = serializers.CharField(read_only=True)
    updated_at = serializers.CharField(read_only=True)


class OrganizationWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=True)


class ProjectSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    organization_id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)
    created_at = serializers.CharField(read_only=True)
    updated_at = serializers.CharField(read_only=True)


class ProjectCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=True)
    organization_id = serializers.IntegerField(
        required=True, help_text="Organization this project belongs to"
    )


class ProjectUpdateSerializer(serializers.Serializer):
    """
    Rename only. Re-parenting a project is deliberately not offered: it would
    change which UserRole rows can reach it, and needs its own explicit
    authorization + re-derivation step. A fork that needs it should add it
    with both the FK write and any denormalized-ancestor recompute in one
    transaction.
    """

    name = serializers.CharField(max_length=255, required=True)


class TaskSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    project_id = serializers.IntegerField(read_only=True)
    organization_id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)
    created_at = serializers.CharField(read_only=True)
    updated_at = serializers.CharField(read_only=True)


class TaskCreateSerializer(serializers.Serializer):
    """No organization_id field — it is always derived from the parent
    project, never accepted from the client. See TaskUseCase.create."""

    name = serializers.CharField(max_length=255, required=True)


class OrganizationRoleSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    organization_id = serializers.IntegerField(read_only=True)
    role_id = serializers.IntegerField(read_only=True)
    role_name = serializers.CharField(read_only=True)


class OrganizationRoleWriteSerializer(serializers.Serializer):
    role_id = serializers.IntegerField(required=True, help_text="Group id to make available")
