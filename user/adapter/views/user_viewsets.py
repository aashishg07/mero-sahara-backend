"""
HTTP Adapter Layer for User operations.
Converts HTTP requests to domain operations using Clean Architecture.
"""

from django.conf import settings
from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated

from activity_log.services.activity_logger import create_log

# Common utilities
from common.decorators import require_permission
from common.exceptions import ForbiddenException
from common.utils import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    NUMERIC_PK,
    Paginator,
)
from common.utils.responses import APIResponse

# Domain and infrastructure
from user.adapter.serializers.user_serializers import (
    UserCreateSerializer,
    UserInviteSerializer,
    UserProfileSerializer,
    UserUpdateSerializer,
)
from user.db.repository.auth_repo import AuthRepo, PasswordResetTokenRepo
from user.db.repository.user_repo import UserRepo
from user.domain.error.errors import UserProfileNotFoundException
from user.domain.usecase.user_usecase import UserUseCase
from user.services.notifications import CeleryNotificationService


class UserViewSet(viewsets.ViewSet):
    """
    HTTP Adapter for User operations.

    Responsibilities:
    1. Validate HTTP input (using DRF serializers)
    2. Convert to domain entities
    3. Execute use case (dependencies injected in __init__)
    4. Convert result to HTTP response (using APIResponse and exception handler)

    NO business logic here - just HTTP ↔ Domain conversion!
    """

    parser_classes = (MultiPartParser, JSONParser, FormParser)
    lookup_value_regex = NUMERIC_PK

    def __init__(self, *args, **kwargs):
        """Initialize use case with dependencies (Dependency Injection)"""
        super().__init__(*args, **kwargs)

        # Initialize UserUseCase once for all methods. auth/token repos and
        # the set-password URL are only used by invite_user.
        self.usecase = UserUseCase(
            user_repository=UserRepo(),
            notification_service=CeleryNotificationService(),
            send_emails=settings.SEND_EMAILS,
            auth_repository=AuthRepo(),
            token_repository=PasswordResetTokenRepo(),
            base_set_password_url=settings.SET_PASSWORD_URL,
        )

    def get_permissions(self):
        """
        Custom permissions for UserViewSet actions.
        - register (public self-signup, routed at /auth/register/): AllowAny
        - other actions: IsAuthenticated (RBAC enforced via @require_permission decorators)
        """
        if self.action == "register":
            return [AllowAny()]
        return super().get_permissions()

    @swagger_auto_schema(
        operation_description=(
            "Lean {id, label} page of users for dropdowns/typeaheads. Same "
            "pagination envelope as every list endpoint; `search` uses the same "
            "three-tier matching as the full user list."
        ),
        manual_parameters=[
            openapi.Parameter(
                "search",
                openapi.IN_QUERY,
                description="Substring/fuzzy match",
                type=openapi.TYPE_STRING,
            ),
            openapi.Parameter("page", openapi.IN_QUERY, type=openapi.TYPE_INTEGER),
            openapi.Parameter("page_size", openapi.IN_QUERY, type=openapi.TYPE_INTEGER),
        ],
        responses={200: "Paginated {id, label} rows"},
    )
    @action(detail=False, methods=["get"], url_path="lookup", url_name="lookup")
    @require_permission("user_can_view")
    def lookup(self, request):
        """Lean {id, label} page of users, for pickers.

        Gated by the same permission as the full list: a lookup is not public
        just because it is small — a name list is still information.
        """
        return APIResponse.list(
            self.usecase.lookup_users(
                search=request.query_params.get("search"),
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
            )
        )

    @swagger_auto_schema(
        operation_description="Get paginated list of users with table fields (user_id, email, username, first_name, last_name, phone, gender, thumbnail, role_count).",
        manual_parameters=[
            openapi.Parameter(
                "search",
                openapi.IN_QUERY,
                description="Search by username, email, or first name",
                type=openapi.TYPE_STRING,
            ),
            openapi.Parameter(
                "page",
                openapi.IN_QUERY,
                description="Page number (default: 1)",
                type=openapi.TYPE_INTEGER,
            ),
            openapi.Parameter(
                "page_size",
                openapi.IN_QUERY,
                description=f"Items per page (default: {DEFAULT_PAGE_SIZE}, max: {MAX_PAGE_SIZE})",
                type=openapi.TYPE_INTEGER,
            ),
        ],
    )
    @require_permission("user_can_view")
    def list(self, request):
        """
        Get paginated list of users with minimal fields.

        Query params:
            - search: Search term (optional)
            - page: Page number (default: 1)
            - page_size: Items per page (default: 10)

        Response format:
            {
                "links": {"next": null, "previous": null},
                "total_pages": 1,
                "count": 5,
                "current_page": 1,
                "page_size": 10,
                "results": [
                    {"user_id": 1, "username": "user1", "email": "user1@example.com"},
                    ...
                ]
            }
        """
        search = request.query_params.get("search")
        page = Paginator.get_page_number(request)
        page_size = Paginator.get_page_size(request)

        # include_deleted is admin-console-only: silently ignored (never a
        # 403) for a caller who only holds user_can_view, so a query string
        # copied from the admin console can't leak deleted rows elsewhere.
        include_deleted = False
        if request.query_params.get("include_deleted") == "true":
            from user.wiring import get_permission_check_usecase

            include_deleted = (
                request.user.is_superuser
                or get_permission_check_usecase().user_has_permission(
                    request.user.id, "user_can_view_deleted"
                )
            )

        # DOMAIN: Execute use case
        user_data = self.usecase.get_user_list(
            search=search, page=page, page_size=page_size, include_deleted=include_deleted
        )

        # ADAPTER: Return success response with data
        return APIResponse.list(user_data)

    @swagger_auto_schema(
        operation_description="Get single user by ID.",
        responses={200: "User profile data", 404: "Not Found"},
    )
    @require_permission("user_can_view")
    def retrieve(self, request, pk=None):
        """
        Get single user by ID.

        Input: User ID in URL path
        Response: User profile data (200) or Not Found (404)
        Exceptions: Raised exceptions are handled by custom_exception_handler
        """
        if pk is None:
            return APIResponse.bad_request("User ID is required")

        # DOMAIN: Execute use case (dependencies injected in __init__)
        user = self.usecase.get_single_user_detail(int(pk))
        if user is None:
            return APIResponse.not_found("User not found")

        data = UserProfileSerializer(user).data
        # The target user's current assignment, so an admin UI can pre-select
        # it instead of presenting a blank form that silently reassigns. Only
        # answerable now that a user holds exactly one role — with many roles
        # there was no single value to show, which is why this used to be
        # hardcoded null on the client.
        assignment = self.usecase.get_role_assignment(int(pk))
        data["role"] = self._role_descriptor(assignment)
        data["scope"] = self._scope_descriptor(assignment)

        # ADAPTER: Return user data
        return APIResponse.retrieve(data)

    @staticmethod
    def _role_descriptor(assignment: dict | None) -> dict | None:
        """The user's assigned role, or None if they hold none."""
        if assignment is None:
            return None

        return {"id": assignment["role_id"], "name": assignment["role_name"]}

    @swagger_auto_schema(
        operation_description="Get the currently authenticated user's profile.",
        responses={200: "Authenticated user profile data", 401: "Unauthorized", 404: "Not Found"},
    )
    @action(
        detail=False,
        methods=["get"],
        url_path="me",
        url_name="me",
        permission_classes=[IsAuthenticated],
    )
    def me(self, request):
        """
        Get the logged-in user's profile.

        Endpoint: GET /api/v1/users/me/
        Permissions: Authenticated users only

        Returns profile fields + is_superuser flag + permissions list + scope.
        Superusers receive an empty permissions list — is_superuser=true implies full access.

        `permissions` is a single flat list in BOTH RBAC modes, deliberately.
        A user holds one role, so there is one permission list; it does not vary
        by scope. That keeps every client-side check (`permissions.includes(x)`)
        working unchanged in a scoped deployment, with no per-scope map to
        merge and no extra request.

        `scope` describes where that role sits:

            null                          -> global role (system-wide), or no
                                             role assigned at all
            {scope_type, scope_id}       -> the assigned entity

        There is no separate hierarchy to resolve or parent id to derive: the
        caller submits scope_type/scope_id as-is wherever a scope is needed
        (e.g. GET /organizations/{id}/, whose scope IS that id) — see
        docs/RBAC_CLIENT_CONTRACT.md.
        """
        user = self.usecase.get_single_user_detail(request.user.id)
        if user is None:
            return APIResponse.not_found("User not found")

        data = UserProfileSerializer(user).data
        # Self-disclosure only; the shared serializer no longer carries this.
        data["is_superuser"] = request.user.is_superuser

        # Superuser has all access — skip permission list (client uses is_superuser flag instead)
        if request.user.is_superuser:
            data["permissions"] = []
        else:
            # Django caches get_all_permissions() on the user object after first call
            # Permissions are stored under app_label 'user' (UserProfile content type)
            data["permissions"] = sorted(
                perm.split(".")[1]
                for perm in request.user.get_all_permissions()
                if perm.startswith("user.")
            )

        data["scope"] = self._scope_descriptor(self.usecase.get_role_assignment(request.user.id))

        return APIResponse.retrieve(data)

    @staticmethod
    def _scope_descriptor(assignment: dict | None) -> dict | None:
        """
        Where this user's role is assigned, or None for a global role (and for
        a user with no UserRole row at all).
        """
        if assignment is None or assignment["is_global"]:
            return None

        return {"scope_type": assignment["scope_type"], "scope_id": assignment["scope_id"]}

    @swagger_auto_schema(
        # No `methods=`: this is an @me.mapping target rather than its own
        # @action, and drf-yasg only accepts `methods` on an action.
        operation_description="Update the currently authenticated user's profile.",
        request_body=UserUpdateSerializer,
        responses={200: "Updated user profile data", 400: "Bad Request", 401: "Unauthorized"},
    )
    @me.mapping.put
    @me.mapping.patch
    def update_profile(self, request):
        """
        Update the logged-in user's profile.

        Fields: phone, first_name, last_name, first_name_ne, last_name_ne,
                middle_name, middle_name_ne, gender, office_number, address, image
        """
        # ADAPTER: Validate HTTP input
        serializer = UserUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        # DOMAIN: Execute use case
        updated_profile = self.usecase.update_user_profile(
            user_id=request.user.id,
            entity=serializer.validated_data,
            image_file=request.FILES.get("image"),
        )

        create_log(
            user=request.user,
            action="update_profile",
            current_data=UserProfileSerializer(updated_profile).data,
        )

        # ADAPTER: Return updated data
        return APIResponse.updated(
            UserProfileSerializer(updated_profile).data, message="Profile updated successfully"
        )

    @swagger_auto_schema(
        operation_description=(
            "Create an account for someone else and email them a single-use "
            "link to set their own password. Takes no password field — the "
            "invitee chooses one, so no credential is ever emailed or known "
            "to the administrator. Requires 'user_can_create'."
        ),
        request_body=UserInviteSerializer,
        responses={
            201: "Invited user profile data",
            400: "Bad Request",
            401: "Unauthorized",
            403: "Forbidden",
            409: "Username or email already exists",
        },
    )
    @action(detail=False, methods=["post"], url_path="invite", url_name="invite")
    @require_permission("user_can_create")
    def invite_user(self, request):
        """
        Invite a new user (admin path).

        Unlike `create` (public registration), this takes no password: the
        account is created inactive with an unusable password, and the
        invitee both sets their password and activates the account through
        the emailed single-use link.
        """
        # ADAPTER: Validate HTTP input
        serializer = UserInviteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        inviter = request.user.get_full_name() or request.user.username

        # DOMAIN: Execute use case
        invited = self.usecase.invite_user(serializer.validated_data, inviter_name=inviter)

        create_log(
            user=request.user,
            action="invite_user",
            current_data=UserProfileSerializer(invited).data,
        )

        # ADAPTER: Return created response
        return APIResponse.created(
            UserProfileSerializer(invited).data,
            message="Invitation sent successfully",
        )

    @swagger_auto_schema(
        # No `methods=`: this is the router's standard detail-update handler,
        # not an @action, and drf-yasg only accepts `methods` on an action.
        operation_description=(
            "Update another user's profile by id. Requires the caller to be the "
            "profile owner, a superuser, or hold 'user_can_update' — the only "
            "self-service path is update_profile (no id) above."
        ),
        request_body=UserUpdateSerializer,
        responses={
            200: "Updated user profile data",
            400: "Bad Request",
            401: "Unauthorized",
            403: "Forbidden",
        },
    )
    def partial_update(self, request, pk=None):
        """
        Update a specific user's profile by id (admin/owner path).

        Authorization: owner OR superuser OR 'user_can_update' permission.
        Fields: same as update_profile.
        """
        target_id = int(pk)
        is_owner = request.user.id == target_id

        if not is_owner and not request.user.is_superuser:
            from user.wiring import get_permission_check_usecase

            if not get_permission_check_usecase().user_has_permission(
                request.user.id, "user_can_update"
            ):
                raise ForbiddenException(
                    "You do not have permission to update this user's profile."
                )

        # ADAPTER: Validate HTTP input
        serializer = UserUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        # DOMAIN: Execute use case
        updated_profile = self.usecase.update_user_profile(
            user_id=target_id,
            entity=serializer.validated_data,
            image_file=request.FILES.get("image"),
        )

        create_log(
            user=request.user,
            action="update_user",
            current_data=UserProfileSerializer(updated_profile).data,
        )

        # ADAPTER: Return updated data
        return APIResponse.updated(
            UserProfileSerializer(updated_profile).data, message="User updated successfully"
        )

    def update(self, request, pk=None):
        """PUT alias for partial_update.

        The pre-router route accepted PATCH and PUT; the router maps
        partial_update to PATCH alone, so PUT needs the standard `update` name.
        Both are partial in effect — UserUpdateSerializer is always
        partial=True, since a PUT that blanked every omitted profile field would
        be a footgun, not a feature.
        """
        return self.partial_update(request, pk=pk)

    @swagger_auto_schema(
        methods=["delete"],
        operation_description="Delete the currently authenticated user's profile image.",
        responses={204: "Image deleted", 401: "Unauthorized"},
    )
    @action(detail=False, methods=["delete"], url_path="me/image", url_name="delete-image")
    def delete_image(self, request):
        """
        Delete the logged-in user's profile image and thumbnail.
        """
        # DOMAIN: Execute use case
        self.usecase.delete_profile_image(request.user.id)

        create_log(user=request.user, action="delete_profile_image", current_data={})

        # ADAPTER: Return no content response
        return APIResponse.deleted()

    @swagger_auto_schema(
        operation_description="Create a new user", request_body=UserCreateSerializer
    )
    def register(self, request):
        """
        Create a new user (public self-registration).

        Input: multipart/form-data or JSON with {username, email, password, first_name, last_name}
        Optional file: image
        Response: Created user object (201), or 404 if self-signup is disabled
        Exceptions: Raised exceptions are handled by custom_exception_handler
        """
        # Signup gate — reads as a genuinely absent route when disabled, not
        # a 403: a client cannot distinguish "route never existed" from
        # "signup is off" (see siteinfo.wiring / SiteInfo.allow_self_signup
        # and the ALLOW_SELF_SIGNUP env override). Checked first, before any
        # serializer work, so an unauthenticated caller never gets a
        # different-shaped response depending on how far a request got.
        from siteinfo.wiring import get_site_info_usecase

        if not get_site_info_usecase().is_self_signup_enabled():
            return APIResponse.not_found()

        # ADAPTER: Validate HTTP input
        serializer = UserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # DOMAIN: Execute use case (dependencies injected in __init__)
        entity = serializer.validated_data
        user = self.usecase.create_user(entity, image_file=request.FILES.get("image"))

        # `user` is a UserProfileEntity: `.id` is the profile row id, `.user`
        # is the User pk. Pass user_id explicitly or the log is misattributed.
        create_log(
            user=user,
            user_id=user.user,
            action="register_user",
            current_data=UserProfileSerializer(user).data,
        )

        # ADAPTER: Return created response
        return APIResponse.created(
            UserProfileSerializer(user).data, message="User created successfully"
        )

    @swagger_auto_schema(
        operation_description="Soft delete a user (reversible)",
        responses={204: "No Content", 404: "Not Found"},
    )
    @require_permission("user_can_delete")
    def destroy(self, request, pk=None):
        """
        Soft delete a user (reversible).

        Input: User ID in URL path
        Response: No content (204)
        Note: This is a soft delete. The user can be restored later.
        Exceptions: Raised exceptions are handled by custom_exception_handler
        """
        if pk is None:
            return APIResponse.bad_request("User ID is required")

        # AUDIT: capture the row while it is still visible to the default manager.
        before_user = self.usecase.get_single_user_detail(int(pk))
        before_data = UserProfileSerializer(before_user).data if before_user else None

        # DOMAIN: Execute use case (dependencies injected in __init__)
        self.usecase.delete_user(int(pk))

        create_log(
            user=request.user,
            action="delete_user",
            before_data=before_data,
            current_data={"user_id": int(pk), "is_deleted": True},
        )

        # ADAPTER: Return no content response
        return APIResponse.deleted()

    @swagger_auto_schema(
        operation_description="Restore a soft-deleted user (admin only)",
        responses={
            200: openapi.Response(
                description="User restored successfully",
                schema=openapi.Schema(
                    type=openapi.TYPE_OBJECT,
                    properties={
                        "message": openapi.Schema(type=openapi.TYPE_STRING),
                        "user_id": openapi.Schema(type=openapi.TYPE_INTEGER),
                        "username": openapi.Schema(type=openapi.TYPE_STRING),
                        "email": openapi.Schema(type=openapi.TYPE_STRING),
                    },
                ),
            ),
            404: "User not found",
        },
    )
    @action(detail=True, methods=["post"], url_path="restore", url_name="restore")
    @require_permission("user_can_restore")
    def restore(self, request, pk=None):
        """
        Restore a soft-deleted user (admin only).

        Endpoint: POST /api/v1/users/{id}/restore/
        Permissions: Admin only

        Input: User ID in URL path
        Response: Restored user info (200) or Not Found (404)
        Exceptions: Raised exceptions are handled by custom_exception_handler
        """
        if pk is None:
            return APIResponse.bad_request("User ID is required")

        # DOMAIN: Execute use case (dependencies injected in __init__)
        user = self.usecase.restore_user(int(pk))

        create_log(
            user=request.user,
            action="restore_user",
            current_data=UserProfileSerializer(user).data,
        )

        # ADAPTER: Return updated response
        return APIResponse.updated(
            UserProfileSerializer(user).data, message="User restored successfully"
        )

    @swagger_auto_schema(
        operation_description="Deactivate a user without deleting it (reversible via activate)",
        responses={200: "User deactivated successfully", 404: "Not Found"},
    )
    @action(detail=True, methods=["post"], url_path="deactivate", url_name="deactivate")
    @require_permission("user_can_update")
    def deactivate(self, request, pk=None):
        """
        Deactivate a user by ID without soft-deleting them.

        Endpoint: POST /api/v1/users/{id}/deactivate/

        Distinct from `destroy` (soft delete): this only flips is_active, so
        the user stays visible in the normal user list — it does not vanish
        the way a soft-deleted row does.

        Input: User ID in URL path
        Response: Updated user info (200) or Not Found (404)
        """
        if pk is None:
            return APIResponse.bad_request("User ID is required")

        user = self.usecase.deactivate_user(int(pk))

        create_log(
            user=request.user,
            action="deactivate_user",
            current_data=UserProfileSerializer(user).data,
        )

        return APIResponse.updated(
            UserProfileSerializer(user).data, message="User deactivated successfully"
        )

    @swagger_auto_schema(
        operation_description="Reactivate a previously deactivated (not deleted) user",
        responses={200: "User activated successfully", 404: "Not Found"},
    )
    @action(detail=True, methods=["post"], url_path="activate", url_name="activate")
    @require_permission("user_can_update")
    def activate(self, request, pk=None):
        """
        Reactivate a user by ID previously deactivated via `deactivate`.

        Endpoint: POST /api/v1/users/{id}/activate/

        Distinct from `restore` (undoes a soft delete): this is for a user
        who was only deactivated, never deleted.

        Input: User ID in URL path
        Response: Updated user info (200) or Not Found (404)
        """
        if pk is None:
            return APIResponse.bad_request("User ID is required")

        user = self.usecase.activate_user(int(pk))

        create_log(
            user=request.user,
            action="activate_user",
            current_data=UserProfileSerializer(user).data,
        )

        return APIResponse.updated(
            UserProfileSerializer(user).data, message="User activated successfully"
        )

    @swagger_auto_schema(
        operation_description="Get soft-deleted users for recovery with DB-level pagination (admin only)",
        manual_parameters=[
            openapi.Parameter(
                "search",
                openapi.IN_QUERY,
                description="Search by username, email, first name, or user ID",
                type=openapi.TYPE_STRING,
            ),
            openapi.Parameter(
                "page",
                openapi.IN_QUERY,
                description="Page number (default: 1)",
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
        responses={200: "Paginated list of deleted users"},
    )
    @action(detail=False, methods=["get"], url_path="deleted", url_name="deleted-list")
    @require_permission("user_can_view_deleted")
    def get_deleted(self, request):
        """
        Get soft-deleted users for recovery (admin only).

        Endpoint: GET /api/v1/users/deleted/?search=<term>&page=1&page_size=10
        Permissions: Admin only

        Query params:
            - search: Optional search term
            - page: Page number (default: 1)
            - page_size: Items per page (default: 10, max: 100)

        Response format:
            {
                "links": {
                    "next": null,
                    "previous": null
                },
                "total_pages": 5,
                "count": 50,
                "current_page": 1,
                "page_size": 10,
                "results": [...]
            }

        Database optimization: Only fetches the requested page from database.
        """
        search = request.query_params.get("search")
        page = Paginator.get_page_number(request)
        page_size = Paginator.get_page_size(request)

        # DOMAIN: Execute use case (dependencies injected in __init__)
        paginated_data = self.usecase.get_deleted_users(
            search=search, page=page, page_size=page_size
        )

        # ADAPTER: Return list response
        return APIResponse.list(paginated_data)

    @swagger_auto_schema(
        operation_description="Permanently delete a user (IRREVERSIBLE - requires user_can_hard_delete)",
        responses={
            200: openapi.Response(
                description="User permanently deleted",
                schema=openapi.Schema(
                    type=openapi.TYPE_OBJECT,
                    properties={
                        "message": openapi.Schema(type=openapi.TYPE_STRING),
                        "warning": openapi.Schema(type=openapi.TYPE_STRING),
                    },
                ),
            ),
            404: "User not found",
        },
    )
    @action(detail=True, methods=["delete"], url_path="hard-delete", url_name="hard-delete")
    @require_permission("user_can_hard_delete")
    def hard_delete(self, request, pk=None):
        """
        Permanently delete a user (IRREVERSIBLE).

        Endpoint: DELETE /api/v1/users/{id}/hard-delete/
        Permissions: user_can_hard_delete (superusers always pass — see
        PermissionRepository.is_superuser). Not hardcoded to superuser: a
        project may grant this to a system-admin role if its threat model
        wants that; the boilerplate default is that nobody holds it.

        WARNING: This operation permanently removes the user from the database
        and CANNOT be undone. Use soft delete (DELETE /api/v1/users/{id}/)
        for reversible deletion.

        Use cases:
        - GDPR compliance (right to be forgotten)
        - Security (compromised account removal)
        - Data cleanup (test users, spam accounts)

        Input: User ID in URL path
        Response: Success message (200) or Not Found (404)
        Exceptions: Raised exceptions are handled by custom_exception_handler
        """
        if pk is None:
            return APIResponse.bad_request("User ID is required")

        # AUDIT: irreversible, so the before-state has to be read first — after
        # the call there is no row left to describe. A user that was already
        # soft-deleted is invisible to the default manager, so before_data can be
        # None; the entry still records who did it and to which id.
        before_user = self.usecase.get_single_user_detail(int(pk))
        before_data = UserProfileSerializer(before_user).data if before_user else None

        # DOMAIN: Execute use case (dependencies injected in __init__)
        try:
            self.usecase.hard_delete_user(int(pk))

            create_log(
                user=request.user,
                action="hard_delete_user",
                before_data=before_data,
                current_data={"user_id": int(pk)},
            )

            # ADAPTER: 204, like every other DELETE in this API. The warning
            # this used to return as a 200 body told the caller nothing they
            # did not already know by issuing the request.
            return APIResponse.deleted()
        except UserProfileNotFoundException:
            return APIResponse.not_found("User not found")
