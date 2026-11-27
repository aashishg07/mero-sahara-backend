"""
UserRole Management ViewSet
API endpoints for scoped role assignment and management
"""

from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from activity_log.services.activity_logger import create_log
from common.decorators import require_permission
from common.exceptions import ForbiddenException
from common.utils import NUMERIC_PK, APIResponse
from user.adapter.serializers.user_role_serializers import (
    ScopeUserSerializer,
    UserRoleAssignSerializer,
    UserRoleRemoveSerializer,
    UserRoleSerializer,
)
from user.db.repository.user_role_repo import UserRoleRepository
from user.domain.usecase.user_role_usecase import UserRoleUseCase


class UserRoleViewSet(viewsets.ViewSet):
    """ViewSet for managing user roles in scopes"""

    permission_classes = [IsAuthenticated]
    lookup_value_regex = NUMERIC_PK

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Inject repository into use case (dependency inversion)
        self.usecase = UserRoleUseCase(UserRoleRepository())

    @swagger_auto_schema(
        operation_description="Assign a role to a user in a specific scope",
        request_body=UserRoleAssignSerializer,
        responses={
            201: openapi.Response("Role assigned successfully", UserRoleSerializer),
            400: "Bad request - Invalid scope or validation error",
            403: "Insufficient permissions",
            404: "User, role, or scope entity not found",
            409: "User already has this role at this scope",
        },
    )
    @action(detail=False, methods=["post"], url_path="assign", url_name="assign")
    @require_permission("role_can_assign")
    def assign_role(self, request):
        """
        Assign a user's role at a scope.

        POST /api/v1/user-roles/assign/
        Body: {
            "user_id": 123,
            "role_id": 1,
            "scope_type": "organization",   // optional; default "global"
            "scope_id": 456                 // required unless scope_type is "global"
        }

        Business Rules:
        - A user holds exactly one role, so assigning a different one REPLACES
          the previous assignment rather than adding to it
        - scope_id must name an entity that exists (of the model registered
          for scope_type in settings.RBAC_SCOPE_MODELS)
        - Re-assigning the identical role at the identical scope is a 409
        - user.groups is synced to the assigned role, which is what makes the
          permission check (has_perm) agree with this table
        """
        serializer = UserRoleAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user_role_data = serializer.validated_data

        # Superusers are exempt (they sit above RBAC/scope entirely) — everyone
        # else must have a second admin change their role, preventing
        # privilege self-escalation via role_can_assign.
        if not request.user.is_superuser and request.user.id == user_role_data.user_id:
            raise ForbiddenException("You cannot change your own role assignment.")

        # No try/except: ValidationException, AlreadyExistsException and
        # ObjectNotFoundException already carry the 400/409/404 that
        # custom_exception_handler renders. This method used to re-map all three
        # by hand — the only place in the codebase catching domain exceptions in
        # a view, and a copy of the handler's table that could only drift from it.
        entity = self.usecase.assign_role_to_user(
            user_id=user_role_data.user_id,
            role_id=user_role_data.role_id,
            scope_type=user_role_data.scope_type,
            scope_id=user_role_data.scope_id,
        )
        create_log(
            user=request.user,
            action="assign_role",
            current_data=dict(UserRoleSerializer(entity).data),
        )

        return APIResponse.created(
            UserRoleSerializer(entity).data,
            message=f"Role ID '{entity.role_id}' assigned successfully",
        )

    @swagger_auto_schema(
        operation_description="Remove a role from a user in a specific scope",
        request_body=UserRoleRemoveSerializer,
        responses={
            200: openapi.Response("Role removed successfully"),
            400: "Bad request",
            403: "Insufficient permissions",
            404: "Role assignment not found",
        },
    )
    @action(detail=False, methods=["post"], url_path="remove", url_name="remove")
    @require_permission("role_can_remove")
    def remove_role(self, request):
        """
        Remove a user's role at a scope.

        POST /api/v1/user-roles/remove/
        Body: {
            "user_id": 123,
            "role_id": 1,
            "scope_type": "organization",   // optional; default "global"
            "scope_id": 456                 // the entity's id the role was assigned at
        }

        Clears the user's group membership too, so the removal takes effect for
        permission checks and not just in this table.
        """
        serializer = UserRoleRemoveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        success = self.usecase.remove_role_from_user(
            user_id=serializer.validated_data["user_id"],
            role_id=serializer.validated_data["role_id"],
            scope_type=serializer.validated_data.get("scope_type", "global"),
            scope_id=serializer.validated_data.get("scope_id"),
        )

        if not success:
            return APIResponse.not_found("Role assignment not found")

        # A revocation is a privilege change and is worth recording in both
        # directions — assign_role logged and this did not. RoleViewSet.
        # remove_from_user already logs; this path was the one that did not.
        create_log(
            user=request.user,
            action="remove_role",
            before_data={
                "user_id": serializer.validated_data["user_id"],
                "role_id": serializer.validated_data["role_id"],
                "scope_type": serializer.validated_data.get("scope_type", "global"),
                "scope_id": serializer.validated_data.get("scope_id"),
            },
            current_data={"user_id": serializer.validated_data["user_id"], "role_id": None},
        )
        return APIResponse.success(
            message=f"Role ID '{serializer.validated_data['role_id']}' removed successfully"
        )

    @swagger_auto_schema(
        operation_description="Get the role a user is assigned at a specific scope",
        manual_parameters=[
            openapi.Parameter(
                "user_id", openapi.IN_PATH, description="User ID", type=openapi.TYPE_INTEGER
            ),
            openapi.Parameter(
                "scope_type",
                openapi.IN_QUERY,
                description="'global' (default) or a key of RBAC_SCOPE_MODELS",
                type=openapi.TYPE_STRING,
                required=False,
            ),
            openapi.Parameter(
                "scope_id",
                openapi.IN_QUERY,
                description="The scope_type entity's id; omit for global",
                type=openapi.TYPE_INTEGER,
                required=False,
            ),
        ],
        responses={
            200: openapi.Response("List of roles", UserRoleSerializer(many=True)),
            400: "Bad request",
            403: "Insufficient permissions",
        },
    )
    @action(detail=True, methods=["get"], url_path="in-scope", url_name="in-scope")
    @require_permission("role_can_view")
    def user_roles_in_scope(self, request, pk=None):
        """
        Get the role a user is assigned at exactly this scope.

        GET /api/v1/user-roles/{user_id}/in-scope/?scope_type=organization&scope_id=456
        Omit both query params to ask about their global assignment.

        Exact match, not reachability: a user whose role sits on the parent
        organization is NOT returned when querying one of its projects, even
        though that role can act there via user.services.scope_access. "Who
        may act here" is the permission check's question, not this endpoint's.
        """
        user_id = int(pk)
        scope_type = request.query_params.get("scope_type", "global")
        scope_id = request.query_params.get("scope_id")

        if scope_id:
            try:
                scope_id = int(scope_id)
            except ValueError:
                return APIResponse.bad_request("scope_id must be an integer")
        else:
            scope_id = None

        entities = self.usecase.get_user_roles_in_scope(user_id, scope_type, scope_id)

        return APIResponse.success(
            {
                "user_id": user_id,
                "scope_type": scope_type,
                "scope_id": scope_id,
                "roles": UserRoleSerializer(entities, many=True).data,
            }
        )

    @swagger_auto_schema(
        operation_description="Get all users assigned directly at a specific scope",
        manual_parameters=[
            openapi.Parameter(
                "scope_type",
                openapi.IN_QUERY,
                description="'global' (default) or a key of RBAC_SCOPE_MODELS",
                type=openapi.TYPE_STRING,
                required=False,
            ),
            openapi.Parameter(
                "scope_id",
                openapi.IN_QUERY,
                description="The scope_type entity's id; omit for global",
                type=openapi.TYPE_INTEGER,
                required=False,
            ),
        ],
        responses={
            200: openapi.Response("List of users with roles", ScopeUserSerializer(many=True)),
            400: "Bad request",
            403: "Insufficient permissions",
        },
    )
    @action(detail=False, methods=["get"], url_path="scope-users", url_name="scope-users")
    @require_permission("role_can_view")
    def scope_users(self, request):
        """
        Get all users assigned directly at this scope.

        GET /api/v1/user-roles/scope-users/?scope_type=organization&scope_id=456
        Omit both query params to list holders of global roles.

        Direct assignments only — someone whose role sits on the parent
        organization can act here but is not listed here.
        """
        scope_type = request.query_params.get("scope_type", "global")
        scope_id = request.query_params.get("scope_id")

        if scope_id:
            try:
                scope_id = int(scope_id)
            except ValueError:
                return APIResponse.bad_request("scope_id must be an integer")
        else:
            scope_id = None

        entities = self.usecase.get_scope_users_with_roles(scope_type, scope_id)

        return APIResponse.success(
            {
                "scope_type": scope_type,
                "scope_id": scope_id,
                "users": ScopeUserSerializer(entities, many=True).data,
            }
        )
