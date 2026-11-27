"""
Organization / Project / per-organization-role endpoints.

The `scope=`/`scope_from_url=` pair on the detail-style actions below is the
whole authorization mechanism scoped roles get on top of `has_perm()`: the
decorator resolves the caller's UserRole once, resolves the model registered
for that scope type in RBAC_SCOPE_MODELS, and checks the URL's `pk` against it
(user/services/scope_access.py). No X-Scope-Id header, no separate scoped
variant of the decorator — the URL *is* the context.

`organization_list` / `organization_add` / `project_list` / `project_add`
can't use `scope=`/`scope_from_url=` — they don't name a single existing
resource in a URL kwarg for the decorator to check (a flat list, or a create
whose target doesn't exist yet). Each calls `tenancy/services/list_scope.py`
instead — see docs/USER_SCOPE.md, which documents this as the pattern
(Option A: derive from the caller's own UserRole) for exactly these two
shapes of endpoint. That module, not this one, is where the decision logic
lives — these views stay a plain parse -> call -> respond adapter.
"""

from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from activity_log.services.activity_logger import create_log
from common.decorators import require_permission
from common.utils import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, NUMERIC_PK, APIResponse, Paginator
from tenancy.adapter.serializers.tenancy_serializers import (
    OrganizationRoleSerializer,
    OrganizationRoleWriteSerializer,
    OrganizationSerializer,
    OrganizationWriteSerializer,
    ProjectCreateSerializer,
    ProjectSerializer,
    ProjectUpdateSerializer,
    TaskCreateSerializer,
    TaskSerializer,
)
from tenancy.db.repository.tenancy_repo import (
    OrganizationRepository,
    OrganizationRoleRepository,
    ProjectRepository,
    TaskRepository,
)
from tenancy.domain.usecase.tenancy_usecase import (
    OrganizationRoleUseCase,
    OrganizationUseCase,
    ProjectUseCase,
    TaskUseCase,
)
from tenancy.models import Task
from tenancy.services.list_scope import (
    DENIED,
    can_create_organization,
    can_create_project,
    organization_filter,
    project_filter,
    resolve_list_scope,
)
from user.services.scope_access import user_can_access

_PAGE_PARAMS = [
    openapi.Parameter(
        "page", openapi.IN_QUERY, description="Page number", type=openapi.TYPE_INTEGER, default=1
    ),
    openapi.Parameter(
        "page_size",
        openapi.IN_QUERY,
        description=f"Items per page (default: {DEFAULT_PAGE_SIZE}, max: {MAX_PAGE_SIZE})",
        type=openapi.TYPE_INTEGER,
        default=DEFAULT_PAGE_SIZE,
    ),
]

_EMPTY_PAGE = {
    "links": {"next": None, "previous": None},
    "total_pages": 0,
    "count": 0,
    "current_page": 1,
    "page_size": DEFAULT_PAGE_SIZE,
    "results": [],
}


class OrganizationViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]
    lookup_value_regex = NUMERIC_PK

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usecase = OrganizationUseCase(OrganizationRepository())
        self.role_usecase = OrganizationRoleUseCase(OrganizationRoleRepository())

    @swagger_auto_schema(
        operation_description=(
            "Lean {id, label} page of organizations for dropdowns. Filtered by "
            "the caller's own UserRole, exactly as the full list is."
        ),
        responses={200: "Paginated {id, label} rows"},
    )
    @action(detail=False, methods=["get"], url_path="lookup", url_name="lookup")
    @require_permission("organization_can_view")
    def lookup(self, request):
        """Lean organization picker feed.

        Scope-filtered through the same resolve_list_scope/organization_filter
        pair as list(). A lookup that skipped it would leak every tenant's
        organization names to any holder of organization_can_view.
        """
        organization_id = organization_filter(resolve_list_scope(request.user))
        if organization_id is DENIED:
            return APIResponse.list(dict(_EMPTY_PAGE))

        return APIResponse.list(
            self.usecase.lookup(
                search=request.query_params.get("search"),
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
                organization_id=organization_id,
            )
        )

    @swagger_auto_schema(
        operation_description="List organizations.",
        manual_parameters=_PAGE_PARAMS,
        responses={200: OrganizationSerializer(many=True), 403: "Insufficient permissions"},
    )
    @require_permission("organization_can_view")
    def list(self, request):
        """
        GET /api/v1/organizations/

        Filtered by the caller's own UserRole (tenancy/services/list_scope.py):
        a global role or superuser sees every organization; an
        organization-scoped role sees only its own; a project-scoped role
        sees only the organization that owns its project.
        """
        organization_id = organization_filter(resolve_list_scope(request.user))
        if organization_id is DENIED:
            return APIResponse.list(dict(_EMPTY_PAGE))

        return APIResponse.list(
            self.usecase.list(
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
                organization_id=organization_id,
            )
        )

    @swagger_auto_schema(
        operation_description="Create an organization.",
        request_body=OrganizationWriteSerializer,
        responses={
            201: OrganizationSerializer,
            400: "Bad request",
            403: "Insufficient permissions",
        },
    )
    @require_permission("organization_can_create")
    def create(self, request):
        """
        POST /api/v1/organizations/

        Only a global role (or superuser) may create a new organization — an
        organization is a root, so a role scoped to an existing organization
        or project has no existing entity to authorize this against.
        """
        if not can_create_organization(resolve_list_scope(request.user)):
            return APIResponse.forbidden("Insufficient permissions")

        serializer = OrganizationWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        entity = self.usecase.create(serializer.validated_data["name"])
        create_log(
            user=request.user,
            action="create_organization",
            current_data=dict(OrganizationSerializer(entity).data),
        )
        return APIResponse.created(
            OrganizationSerializer(entity).data, message="Organization created successfully"
        )

    @swagger_auto_schema(
        operation_description="Get one organization.",
        responses={200: OrganizationSerializer, 404: "Not found"},
    )
    @require_permission("organization_can_view", scope="organization", scope_from_url="pk")
    def retrieve(self, request, pk=None):
        """GET /api/v1/organizations/{id}/"""
        return APIResponse.retrieve(OrganizationSerializer(self.usecase.get(int(pk))).data)

    @swagger_auto_schema(
        operation_description="Rename an organization.",
        request_body=OrganizationWriteSerializer,
        responses={200: OrganizationSerializer, 404: "Not found"},
    )
    @require_permission("organization_can_update", scope="organization", scope_from_url="pk")
    def partial_update(self, request, pk=None):
        """PATCH /api/v1/organizations/{id}/"""
        serializer = OrganizationWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        before = OrganizationSerializer(self.usecase.get(int(pk))).data
        entity = self.usecase.update(int(pk), serializer.validated_data["name"])
        create_log(
            user=request.user,
            action="update_organization",
            before_data=dict(before),
            current_data=dict(OrganizationSerializer(entity).data),
        )
        return APIResponse.updated(
            OrganizationSerializer(entity).data, message="Organization updated successfully"
        )

    @swagger_auto_schema(
        operation_description="Delete an organization and every project under it.",
        responses={204: "Deleted", 404: "Not found"},
    )
    @require_permission("organization_can_delete", scope="organization", scope_from_url="pk")
    def destroy(self, request, pk=None):
        """
        DELETE /api/v1/organizations/{id}/

        Removes the organization, every project under it, and any UserRole
        scoped to either (see tenancy/db/repository/tenancy_repo.py).
        """
        before = OrganizationSerializer(self.usecase.get(int(pk))).data

        if not self.usecase.delete(int(pk)):
            return APIResponse.not_found("Organization not found")

        create_log(user=request.user, action="delete_organization", before_data=dict(before))
        return APIResponse.deleted()

    # ── roles available to an organization ────────────────────────────────

    @swagger_auto_schema(
        operation_description="List the roles this organization may assign.",
        responses={200: OrganizationRoleSerializer(many=True), 403: "Insufficient permissions"},
    )
    @action(detail=True, methods=["get"], url_path="roles", url_name="roles")
    @require_permission("role_can_view", scope="organization", scope_from_url="pk")
    def organization_roles(self, request, pk=None):
        """
        GET /api/v1/organizations/{id}/roles/

        The per-organization role filter. Roles are Django Groups in one global
        namespace, so this join — not any naming convention — is what decides
        which of them belong to this organization.
        """
        entities = self.role_usecase.list_for_organization(int(pk))
        return APIResponse.list(
            {
                "organization_id": int(pk),
                "roles": OrganizationRoleSerializer(entities, many=True).data,
            }
        )

    @swagger_auto_schema(
        operation_description="Make a role available to this organization.",
        request_body=OrganizationRoleWriteSerializer,
        responses={201: OrganizationRoleSerializer, 404: "Not found", 409: "Already available"},
    )
    @action(detail=True, methods=["post"], url_path="roles/add", url_name="role-add")
    @require_permission("organization_can_update", scope="organization", scope_from_url="pk")
    def organization_role_add(self, request, pk=None):
        """POST /api/v1/organizations/{id}/roles/add/"""
        serializer = OrganizationRoleWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        entity = self.role_usecase.add(int(pk), serializer.validated_data["role_id"])
        create_log(
            user=request.user,
            action="add_organization_role",
            current_data=dict(OrganizationRoleSerializer(entity).data),
        )
        return APIResponse.created(
            OrganizationRoleSerializer(entity).data, message="Role added to organization"
        )

    @swagger_auto_schema(
        operation_description="Remove a role from this organization.",
        request_body=OrganizationRoleWriteSerializer,
        responses={200: "Removed", 404: "Not found"},
    )
    @action(detail=True, methods=["post"], url_path="roles/remove", url_name="role-remove")
    @require_permission("organization_can_update", scope="organization", scope_from_url="pk")
    def organization_role_remove(self, request, pk=None):
        """POST /api/v1/organizations/{id}/roles/remove/"""
        serializer = OrganizationRoleWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if not self.role_usecase.remove(int(pk), serializer.validated_data["role_id"]):
            return APIResponse.not_found("Role is not available to this organization")

        create_log(user=request.user, action="remove_organization_role")
        return APIResponse.success(message="Role removed from organization")


class ProjectViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]
    lookup_value_regex = NUMERIC_PK

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usecase = ProjectUseCase(ProjectRepository())

    @swagger_auto_schema(
        operation_description=(
            "Lean {id, label} page of projects for dropdowns. Filtered by the "
            "caller's own UserRole; `organization_id` only narrows within it."
        ),
        responses={200: "Paginated {id, label} rows"},
    )
    @action(detail=False, methods=["get"], url_path="lookup", url_name="lookup")
    @require_permission("project_can_view")
    def lookup(self, request):
        """Lean project picker feed, for cascading org -> project selects.

        Same scope resolution as list(): a requested organization_id can only
        narrow what the caller's role already permits, never widen it.
        """
        requested = request.query_params.get("organization_id")
        try:
            requested_organization_id = int(requested) if requested else None
        except (TypeError, ValueError):
            return APIResponse.bad_request("organization_id must be an integer")

        resolved = project_filter(resolve_list_scope(request.user), requested_organization_id)
        if resolved is DENIED:
            return APIResponse.list(dict(_EMPTY_PAGE))
        organization_id, project_id = resolved

        return APIResponse.list(
            self.usecase.lookup(
                search=request.query_params.get("search"),
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
                organization_id=organization_id,
                project_id=project_id,
            )
        )

    @swagger_auto_schema(
        operation_description="List projects, optionally filtered to one organization.",
        manual_parameters=_PAGE_PARAMS
        + [
            openapi.Parameter(
                "organization_id",
                openapi.IN_QUERY,
                description="Restrict to one organization",
                type=openapi.TYPE_INTEGER,
                required=False,
            )
        ],
        responses={200: ProjectSerializer(many=True), 403: "Insufficient permissions"},
    )
    @require_permission("project_can_view")
    def list(self, request):
        """
        GET /api/v1/projects/?organization_id=1

        `organization_id` is a caller-supplied *narrowing* within what the
        caller can already reach — never trusted on its own. Filtered by the
        caller's own UserRole (tenancy/services/list_scope.py): a global role
        or superuser may pass any organization_id (or none, for everything);
        an organization-scoped role is forced to its own organization
        regardless of what it requests; a project-scoped role sees only its
        one project.
        """
        requested_organization_id = request.query_params.get("organization_id")
        if requested_organization_id:
            try:
                requested_organization_id = int(requested_organization_id)
            except ValueError:
                return APIResponse.bad_request("organization_id must be an integer")
        else:
            requested_organization_id = None

        result = project_filter(resolve_list_scope(request.user), requested_organization_id)
        if result is DENIED:
            return APIResponse.list(dict(_EMPTY_PAGE))
        organization_id, project_id = result

        return APIResponse.list(
            self.usecase.list(
                organization_id=organization_id,
                project_id=project_id,
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
            )
        )

    @swagger_auto_schema(
        operation_description="Create a project inside an organization.",
        request_body=ProjectCreateSerializer,
        responses={201: ProjectSerializer, 400: "Bad request", 404: "Organization not found"},
    )
    @require_permission("project_can_create")
    def create(self, request):
        """
        POST /api/v1/projects/

        `organization_id` in the body names the new project's parent — never
        trusted on its own. A global role (or superuser) may target any
        organization; an organization-scoped role may only target its own;
        a project-scoped role has no organization-level standing and is
        always denied (creating a project isn't "acting on" the one project
        it's scoped to).
        """
        serializer = ProjectCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target_organization_id = serializer.validated_data["organization_id"]

        if not can_create_project(resolve_list_scope(request.user), target_organization_id):
            return APIResponse.forbidden("Insufficient permissions")

        entity = self.usecase.create(
            name=serializer.validated_data["name"],
            organization_id=target_organization_id,
        )
        create_log(
            user=request.user,
            action="create_project",
            current_data=dict(ProjectSerializer(entity).data),
        )
        return APIResponse.created(
            ProjectSerializer(entity).data, message="Project created successfully"
        )

    @swagger_auto_schema(
        operation_description="Get one project.",
        responses={200: ProjectSerializer, 404: "Not found"},
    )
    @require_permission("project_can_view", scope="project", scope_from_url="pk")
    def retrieve(self, request, pk=None):
        """GET /api/v1/projects/{id}/"""
        return APIResponse.retrieve(ProjectSerializer(self.usecase.get(int(pk))).data)

    @swagger_auto_schema(
        operation_description="Rename a project.",
        request_body=ProjectUpdateSerializer,
        responses={200: ProjectSerializer, 404: "Not found"},
    )
    @require_permission("project_can_update", scope="project", scope_from_url="pk")
    def partial_update(self, request, pk=None):
        """PATCH /api/v1/projects/{id}/ — rename only; see the serializer."""
        serializer = ProjectUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        before = ProjectSerializer(self.usecase.get(int(pk))).data
        entity = self.usecase.update(int(pk), serializer.validated_data["name"])
        create_log(
            user=request.user,
            action="update_project",
            before_data=dict(before),
            current_data=dict(ProjectSerializer(entity).data),
        )
        return APIResponse.updated(
            ProjectSerializer(entity).data, message="Project updated successfully"
        )

    @swagger_auto_schema(
        operation_description="Delete a project.", responses={204: "Deleted", 404: "Not found"}
    )
    @require_permission("project_can_delete", scope="project", scope_from_url="pk")
    def destroy(self, request, pk=None):
        """DELETE /api/v1/projects/{id}/"""
        before = ProjectSerializer(self.usecase.get(int(pk))).data

        if not self.usecase.delete(int(pk)):
            return APIResponse.not_found("Project not found")

        create_log(user=request.user, action="delete_project", before_data=dict(before))
        return APIResponse.deleted()


def _task_permission_denied(request, task_id) -> bool:
    """
    Manual scope check for a Task, per docs/PERMISSIONS.md "Programmatic
    check" — Task is a leaf, not itself a key of RBAC_SCOPE_MODELS, so
    `require_permission`'s `scope=` (which resolves a *registered* scope
    type's own model) cannot express "check this Task's ancestor columns
    against whichever scope_type the caller's role holds". can_access
    already does exactly that when handed the Task model directly;
    user_can_access wires it in with the superuser bypass applied first (a
    superuser may hold no UserRole at all, and can_access denies on None).

    Returns True when the request should be denied.
    """
    return not user_can_access(request.user, Task, task_id)


class TaskViewSet(viewsets.ViewSet):
    """
    Tasks — the level below Project, added specifically to prove the
    denormalized-ancestor pattern against real code: `organization_id` on
    Task is copied from its project at create time (TaskUseCase.create), so
    `GET /tasks/{id}/` is reachable by an organization-scoped role (via that
    column) and a project-scoped role (via `project_id`) alike — same
    endpoint, two different `can_access` branches. See
    .claude/rules/rbac.md, "Denormalized ancestor columns".

    `task_list`/`task_add` are nested under a real project id path segment
    (`/projects/{project_id}/tasks/`), not a `?project_id=` query param like
    `project_list` — `scope_from_url` only reads Django URL kwargs, so a
    query param could not be scope-checked by the existing decorator. This
    is the one place in the app where that distinction is load-bearing.
    """

    permission_classes = [IsAuthenticated]
    lookup_value_regex = NUMERIC_PK

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usecase = TaskUseCase(TaskRepository())

    @swagger_auto_schema(
        operation_description="List tasks under a project.",
        manual_parameters=_PAGE_PARAMS,
        responses={200: TaskSerializer(many=True), 403: "Insufficient permissions"},
    )
    @require_permission("task_can_view", scope="project", scope_from_url="project_id")
    def task_list(self, request, project_id=None):
        """GET /api/v1/projects/{project_id}/tasks/"""
        return APIResponse.list(
            self.usecase.list_for_project(
                int(project_id),
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
            )
        )

    @swagger_auto_schema(
        operation_description="Create a task under a project.",
        request_body=TaskCreateSerializer,
        responses={201: TaskSerializer, 400: "Bad request", 404: "Project not found"},
    )
    @require_permission("task_can_create", scope="project", scope_from_url="project_id")
    def task_add(self, request, project_id=None):
        """POST /api/v1/projects/{project_id}/tasks/"""
        serializer = TaskCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        entity = self.usecase.create(
            name=serializer.validated_data["name"], project_id=int(project_id)
        )
        create_log(
            user=request.user, action="create_task", current_data=dict(TaskSerializer(entity).data)
        )
        return APIResponse.created(TaskSerializer(entity).data, message="Task created successfully")

    @swagger_auto_schema(
        operation_description="Get one task.",
        responses={200: TaskSerializer, 403: "Insufficient permissions", 404: "Not found"},
    )
    @require_permission("task_can_view")
    def retrieve(self, request, pk=None):
        """GET /api/v1/tasks/{id}/ — scope-checked manually; see _task_permission_denied."""
        if _task_permission_denied(request, int(pk)):
            return APIResponse.forbidden("Insufficient permissions")
        return APIResponse.retrieve(TaskSerializer(self.usecase.get(int(pk))).data)

    @swagger_auto_schema(
        operation_description="Delete a task.",
        responses={204: "Deleted", 403: "Insufficient permissions", 404: "Not found"},
    )
    @require_permission("task_can_delete")
    def destroy(self, request, pk=None):
        """DELETE /api/v1/tasks/{id}/ — scope-checked manually; see _task_permission_denied."""
        if _task_permission_denied(request, int(pk)):
            return APIResponse.forbidden("Insufficient permissions")

        before = TaskSerializer(self.usecase.get(int(pk))).data
        if not self.usecase.delete(int(pk)):
            return APIResponse.not_found("Task not found")

        create_log(user=request.user, action="delete_task", before_data=dict(before))
        return APIResponse.deleted()
