"""
Role Management ViewSet
API endpoints for role CRUD and user-role assignments
"""

from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from activity_log.services.activity_logger import create_log
from common.decorators import require_permission
from common.exceptions import ForbiddenException
from common.utils import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, NUMERIC_PK, APIResponse, Paginator
from user.adapter.serializers.role_serializers import (
    AssignRoleSerializer,
    RoleCreateResponseSerializer,
    RoleCreateSerializer,
    RolePermissionAssignSerializer,
    RoleSerializer,
    RoleUpdateSerializer,
)
from user.db.repository.permission_repo import PermissionRepository
from user.domain.usecase.role_management_usecase import RoleManagementUseCase


class RoleViewSet(viewsets.ViewSet):
    """ViewSet for managing roles and role assignments"""

    permission_classes = [IsAuthenticated]
    lookup_value_regex = NUMERIC_PK

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usecase = RoleManagementUseCase(PermissionRepository())

    @swagger_auto_schema(
        operation_description="Create a new role",
        request_body=RoleCreateSerializer,
        responses={
            201: openapi.Response("Role created successfully", RoleCreateResponseSerializer),
            400: "Bad request - Invalid role data",
            403: "Insufficient permissions",
            409: "Role already exists",
        },
    )
    @require_permission("role_can_create")
    def create(self, request):
        """
        Create a new role.

        POST /api/v1/roles/
        Body: {
            "name": "Manager",
            "description": "Manager role"
        }

        Business Rules:
        - Name cannot be empty
        - Cannot use reserved names (superuser, admin, system)
        - Permissions are assigned separately via dedicated endpoints
        """
        serializer = RoleCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role_data = serializer.validated_data

        role = self.usecase.create_role(name=role_data.name, description=role_data.description)
        create_log(
            user=request.user,
            action="create_role",
            current_data=dict(RoleCreateResponseSerializer(role).data),
        )

        return APIResponse.created(
            RoleCreateResponseSerializer(role).data, message="Role created successfully"
        )

    @swagger_auto_schema(
        operation_description="Lean {id, label} page of roles for dropdowns.",
        responses={200: "Paginated {id, label} rows"},
    )
    @action(detail=False, methods=["get"], url_path="lookup", url_name="lookup")
    @require_permission("role_can_view")
    def lookup(self, request):
        """Lean role picker feed."""
        return APIResponse.list(
            self.usecase.lookup(
                search=request.query_params.get("search"),
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
            )
        )

    @swagger_auto_schema(
        operation_description="List all roles with their permissions and pagination.",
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
            200: openapi.Response("Paginated list of roles", RoleSerializer(many=True)),
            403: "Insufficient permissions",
        },
    )
    @require_permission("role_can_view")
    def list(self, request):
        """
        List all roles with pagination.

        GET /api/v1/roles/
        """
        paginated_data = self.usecase.list_all_roles(
            page=Paginator.get_page_number(request),
            page_size=Paginator.get_page_size(request),
        )
        return APIResponse.list(paginated_data)

    @swagger_auto_schema(
        operation_description="Get a specific role by ID with its permissions",
        responses={
            200: openapi.Response("Role details", RoleSerializer),
            404: "Role not found",
            403: "Insufficient permissions",
        },
    )
    @require_permission("role_can_view")
    def retrieve(self, request, pk=None):
        """
        Get a specific role by ID.

        GET /api/v1/roles/{pk}/
        """
        role = self.usecase.get_role(pk)
        if role:
            return APIResponse.success(RoleSerializer(role).data)
        return APIResponse.not_found("Role not found")

    @swagger_auto_schema(
        operation_description="Update a role's name and/or description",
        request_body=RoleUpdateSerializer,
        responses={
            200: openapi.Response("Role updated successfully", RoleSerializer),
            404: "Role not found",
            400: "Bad request - Invalid role data",
            403: "Insufficient permissions",
            409: "Another role already has that name",
        },
    )
    @require_permission("role_can_update")
    def partial_update(self, request, pk=None):
        """
        Update a role's name and/or description.

        PATCH /api/v1/roles/{pk}/
        Body: {
            "name": "Updated name",
            "description": "Updated description"
        }

        Note: Permissions are updated separately.
        """
        serializer = RoleUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role_data = serializer.validated_data
        before_role = self.usecase.get_role(pk)
        before_data = dict(RoleSerializer(before_role).data) if before_role else None

        role = self.usecase.update_role(
            id=pk, description=role_data.description, name=role_data.name
        )
        create_log(
            user=request.user,
            action="update_role",
            before_data=before_data,
            current_data=dict(RoleSerializer(role).data),
        )

        return APIResponse.success(RoleSerializer(role).data, message="Role updated successfully")

    @swagger_auto_schema(
        operation_description="Assign multiple permissions to a role",
        request_body=RolePermissionAssignSerializer,
        responses={
            200: openapi.Response("Permissions assigned successfully", RoleSerializer),
            404: "Role not found",
            400: "Bad request - Invalid permission data",
            403: "Insufficient permissions",
        },
    )
    @action(detail=True, methods=["post"], url_path="permissions", url_name="assign-permissions")
    @require_permission("role_can_update")
    def assign_permissions(self, request, pk=None):
        """
        Assign multiple permissions to a role.

        POST /api/v1/roles/{pk}/permissions/
        Body: {
            "permission_codes": ["user_can_view", "user_can_update"]
        }
        """
        serializer = RolePermissionAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        before_role = self.usecase.get_role(pk)
        before_data = dict(RoleSerializer(before_role).data) if before_role else None

        role = self.usecase.assign_permissions_to_role(
            role_id=pk, permission_codes=serializer.validated_data["permission_codes"]
        )
        create_log(
            user=request.user,
            action="assign_role_permissions",
            before_data=before_data,
            current_data=dict(RoleSerializer(role).data),
        )

        return APIResponse.success(
            RoleSerializer(role).data, message="Permissions assigned successfully"
        )

    @swagger_auto_schema(
        operation_description="Delete a role (also removes role from all users)",
        responses={
            204: "Role deleted",
            404: "Role not found",
            403: "Insufficient permissions",
        },
    )
    @require_permission("role_can_delete")
    def destroy(self, request, pk=None):
        """
        Delete a role.

        DELETE /api/v1/roles/{pk}/
        """
        # AUDIT: read the role before it is gone; nothing describes it afterwards.
        before_role = self.usecase.get_role(pk)
        before_data = dict(RoleSerializer(before_role).data) if before_role else None

        success = self.usecase.delete_role(pk)
        if success:
            create_log(
                user=request.user,
                action="delete_role",
                before_data=before_data,
                current_data={"role_id": int(pk)},
            )
            return APIResponse.deleted()
        return APIResponse.not_found("Role not found")

    @swagger_auto_schema(
        operation_description="Assign a role to a user",
        request_body=AssignRoleSerializer,
        responses={
            200: "Role assigned to user successfully",
            400: "Bad request - User or role not found",
            403: "Insufficient permissions",
        },
    )
    @action(detail=False, methods=["post"], url_path="assign-user", url_name="assign-user")
    @require_permission("role_can_assign")
    def assign_to_user(self, request):
        """
        Assign a role to a user.

        POST /api/v1/roles/assign-user/
        Body: {
            "user_id": 1,
            "role_id": 1,
            "scope_type": "organization",   // optional; default "global"
            "scope_id": 4                   // required unless scope_type is "global"
        }

        A user holds exactly one role, so this REPLACES any previous
        assignment rather than adding to it. It also syncs user.groups to the
        assigned role, which is what makes the permission check agree with what
        this endpoint just recorded.

        scope_id must name an entity that actually exists (of the model
        registered for scope_type in settings.RBAC_SCOPE_MODELS) — validated
        here, at assignment time, since the field isn't database-FK-backed.
        """
        serializer = AssignRoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Superusers are exempt (they sit above RBAC/scope entirely) — everyone
        # else must have a second admin change their role, preventing
        # privilege self-escalation via role_can_assign.
        if (
            not request.user.is_superuser
            and request.user.id == serializer.validated_data["user_id"]
        ):
            raise ForbiddenException("You cannot change your own role assignment.")

        scope_type = serializer.validated_data.get("scope_type", "global")
        scope_id = serializer.validated_data.get("scope_id")
        success = self.usecase.assign_role_to_user(
            user_id=serializer.validated_data["user_id"],
            role_id=serializer.validated_data["role_id"],
            scope_type=scope_type,
            scope_id=scope_id,
        )

        if success:
            create_log(
                user=request.user,
                action="assign_role",
                current_data={
                    "user_id": serializer.validated_data["user_id"],
                    "role_id": serializer.validated_data["role_id"],
                    "scope_type": scope_type,
                    "scope_id": scope_id,
                },
            )
            return APIResponse.success(message="Role assigned to user successfully")
        return APIResponse.bad_request(
            "Failed to assign role. User, role, or scope entity not found."
        )

    @swagger_auto_schema(
        operation_description="Remove a role from a user",
        request_body=AssignRoleSerializer,
        responses={
            200: "Role removed from user successfully",
            400: "Bad request - User or role not found",
            403: "Insufficient permissions",
        },
    )
    @action(detail=False, methods=["post"], url_path="remove-user", url_name="remove-user")
    @require_permission("role_can_remove")
    def remove_from_user(self, request):
        """
        Remove a role from a user.

        POST /api/v1/roles/remove-user/
        Body: {
            "user_id": 1,
            "role_id": 1
        }
        """
        serializer = AssignRoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        success = self.usecase.remove_role_from_user(
            user_id=serializer.validated_data["user_id"],
            role_id=serializer.validated_data["role_id"],
        )

        if success:
            # Grants were audited (assign_to_user) while revocations were not —
            # a privilege change is worth recording in both directions.
            create_log(
                user=request.user,
                action="remove_role",
                before_data={
                    "user_id": serializer.validated_data["user_id"],
                    "role_id": serializer.validated_data["role_id"],
                },
                current_data={"user_id": serializer.validated_data["user_id"], "role_id": None},
            )
            return APIResponse.success(message="Role removed from user successfully")
        return APIResponse.bad_request("Failed to remove role. User or role not found.")
