"""
Permission Management ViewSet
API endpoints for permission CRUD operations
"""

from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema
from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from activity_log.services.activity_logger import create_log
from common.decorators import require_permission, require_superuser
from common.utils import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, NUMERIC_PK, APIResponse, Paginator
from user.adapter.serializers.permission_serializers import (
    PermissionCreateSerializer,
    PermissionSerializer,
    PermissionUpdateSerializer,
)
from user.db.repository.permission_repo import PermissionRepository
from user.domain.usecase.permission_management_usecase import PermissionManagementUseCase


class PermissionViewSet(viewsets.ViewSet):
    """ViewSet for managing permissions"""

    permission_classes = [IsAuthenticated]
    lookup_value_regex = NUMERIC_PK

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usecase = PermissionManagementUseCase(PermissionRepository())

    @swagger_auto_schema(
        operation_description="Create a new permission",
        request_body=PermissionCreateSerializer,
        responses={
            201: openapi.Response("Permission created successfully", PermissionSerializer),
            400: "Bad request - Invalid permission data",
            403: "Superuser only",
            409: "Permission already exists",
        },
    )
    @require_superuser
    def create(self, request):
        """
        Create a new permission.

        POST /api/v1/permissions/
        Body: {
            "code": "user_can_delete",
            "description": "Can delete users"
        }

        Superuser only — deliberately NOT a grantable permission. Every codename
        is hardcoded into a @require_permission(...) call in source, so a
        permission created here gates nothing until matching code ships. Creating
        one is a development act, not an administrative one.

        Business Rules:
        - Code must use underscore format (e.g., 'user_can_delete')
        - Description cannot be empty
        """
        serializer = PermissionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        permission_data = serializer.validated_data

        permission = self.usecase.create_permission(
            code=permission_data.code, description=permission_data.description
        )
        create_log(
            user=request.user,
            action="create_permission",
            current_data=dict(PermissionSerializer(permission).data),
        )

        return APIResponse.created(
            PermissionSerializer(permission).data, message="Permission created successfully"
        )

    @swagger_auto_schema(
        operation_description="List all available permissions with pagination.",
        manual_parameters=[
            openapi.Parameter(
                "page",
                openapi.IN_QUERY,
                description="Page number",
                type=openapi.TYPE_INTEGER,
                default=1,
            ),
            openapi.Parameter(
                "page_size",
                openapi.IN_QUERY,
                description=f"Items per page (default: {DEFAULT_PAGE_SIZE}, max: {MAX_PAGE_SIZE})",
                type=openapi.TYPE_INTEGER,
                default=DEFAULT_PAGE_SIZE,
            ),
        ],
        responses={
            200: openapi.Response("Paginated list of permissions", PermissionSerializer(many=True)),
            403: "Insufficient permissions",
        },
    )
    @require_permission("permission_can_view")
    def list(self, request):
        """
        List all permissions with pagination.

        GET /api/v1/permissions/
        """
        paginated_data = self.usecase.list_all_permissions(
            search=request.query_params.get("search"),
            page=Paginator.get_page_number(request),
            page_size=Paginator.get_page_size(request),
        )
        return APIResponse.list(paginated_data)

    @swagger_auto_schema(
        operation_description="Get a specific permission by ID",
        responses={
            200: openapi.Response("Permission details", PermissionSerializer),
            404: "Permission not found",
            403: "Insufficient permissions",
        },
    )
    @require_permission("permission_can_view")
    def retrieve(self, request, pk=None):
        """
        Get a specific permission by ID.

        GET /api/v1/permissions/{pk}/
        """
        permission = self.usecase.get_permission(int(pk))
        if permission:
            return APIResponse.success(PermissionSerializer(permission).data)
        return APIResponse.not_found("Permission not found")

    @swagger_auto_schema(
        operation_description="Update a permission's description",
        request_body=PermissionUpdateSerializer,
        responses={
            200: openapi.Response("Permission updated successfully", PermissionSerializer),
            404: "Permission not found",
            400: "Bad request - Invalid description",
            403: "Superuser only",
        },
    )
    @require_superuser
    def partial_update(self, request, pk=None):
        """
        Update a permission's description.

        PATCH /api/v1/permissions/{pk}/
        Body: {
            "description": "Updated description"
        }

        Superuser only — see create_permission. Note the permission code itself
        cannot be changed: it is referenced by codename in source.
        """
        serializer = PermissionUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        permission_data = serializer.validated_data
        before_permission = self.usecase.get_permission(int(pk))
        before_data = (
            dict(PermissionSerializer(before_permission).data) if before_permission else None
        )

        permission = self.usecase.update_permission(
            permission_id=pk, description=permission_data.description
        )
        create_log(
            user=request.user,
            action="update_permission",
            before_data=before_data,
            current_data=dict(PermissionSerializer(permission).data),
        )

        return APIResponse.success(
            PermissionSerializer(permission).data, message="Permission updated successfully"
        )

    def update(self, request, pk=None):
        """PUT alias for partial_update.

        The router maps `partial_update` to PATCH alone, and only PUT existed
        here before — so both verbs now work rather than trading one 405 for
        another. Description is the only mutable field either way; the codename
        is referenced from source and cannot change.
        """
        return self.partial_update(request, pk=pk)

    @swagger_auto_schema(
        operation_description="Delete a permission (also removes from all roles)",
        responses={
            204: "Permission deleted",
            404: "Permission not found",
            403: "Superuser only",
        },
    )
    @require_superuser
    def destroy(self, request, pk=None):
        """
        Delete a permission.

        DELETE /api/v1/permissions/{pk}/

        Superuser only — see create_permission. Destructive: deleting a codename
        that a @require_permission(...) call still references makes that endpoint
        unreachable for every non-superuser.
        """
        # AUDIT: read the row before it is gone; nothing describes it after.
        # create/update in this file both logged and only delete did not — the
        # most destructive of the three, and the one that can silently make an
        # endpoint unreachable for every non-superuser.
        before_permission = self.usecase.get_permission(int(pk))
        before_data = (
            dict(PermissionSerializer(before_permission).data) if before_permission else None
        )

        if not self.usecase.delete_permission(pk):
            return APIResponse.not_found("Permission not found")

        create_log(
            user=request.user,
            action="delete_permission",
            before_data=before_data,
            current_data={"permission_id": int(pk)},
        )
        return APIResponse.deleted()
