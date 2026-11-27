from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from activity_log.adapter.serializers.activity_log_serializers import ActivityLogSerializer
from activity_log.db.repository.activity_log_repo import ActivityLogRepository
from activity_log.domain.usecase.activity_log_usecase import ActivityLogUseCase
from common.decorators import require_permission
from common.utils import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, NUMERIC_PK, APIResponse, Paginator


class ActivityLogViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]
    lookup_value_regex = NUMERIC_PK

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usecase = ActivityLogUseCase(ActivityLogRepository())

    @swagger_auto_schema(
        operation_description="List activity logs with optional filters.",
        manual_parameters=[
            openapi.Parameter(
                "search",
                openapi.IN_QUERY,
                description="Search action, message, or username",
                type=openapi.TYPE_STRING,
            ),
            openapi.Parameter(
                "action",
                openapi.IN_QUERY,
                description="Filter by exact action",
                type=openapi.TYPE_STRING,
            ),
            openapi.Parameter(
                "user_id",
                openapi.IN_QUERY,
                description="Filter by user ID",
                type=openapi.TYPE_INTEGER,
            ),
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
        responses={200: ActivityLogSerializer(many=True)},
    )
    @require_permission("activity_log_can_view")
    def list(self, request):
        user_id_raw = request.query_params.get("user_id")
        user_id = None
        if user_id_raw:
            try:
                user_id = int(user_id_raw)
            except (ValueError, TypeError):
                return APIResponse.bad_request("user_id must be an integer")

        paginated_data = self.usecase.list_logs(
            search=request.query_params.get("search"),
            action=request.query_params.get("action"),
            user_id=user_id,
            page=Paginator.get_page_number(request),
            page_size=Paginator.get_page_size(request),
        )

        # ADAPTER: Map results to serializer
        paginated_data["results"] = ActivityLogSerializer(paginated_data["results"], many=True).data
        return APIResponse.list(paginated_data)

    @swagger_auto_schema(
        operation_description="List the authenticated user's own activity log entries.",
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
            ),
        ],
        responses={200: ActivityLogSerializer(many=True)},
    )
    @action(detail=False, url_path="me", url_name="me")
    def list_my_logs(self, request):
        """
        Own-activity feed — no RBAC permission required, just authentication.
        Unlike list_logs, user_id is never taken from query params: always
        forced to request.user.id so a caller cannot pass a different id to
        read someone else's history without holding activity_log_can_view.
        """
        paginated_data = self.usecase.list_logs(
            user_id=request.user.id,
            page=Paginator.get_page_number(request),
            page_size=Paginator.get_page_size(request),
        )
        paginated_data["results"] = ActivityLogSerializer(paginated_data["results"], many=True).data
        return APIResponse.list(paginated_data)

    @swagger_auto_schema(
        operation_description="Get a single activity log detail including before/after data.",
        responses={200: ActivityLogSerializer, 404: "Not Found"},
    )
    @require_permission("activity_log_can_view")
    def retrieve(self, request, pk=None):
        """
        Get single activity log detail.
        """
        if pk is None:
            return APIResponse.bad_request("Log ID is required")

        try:
            log_id = int(pk)
        except (ValueError, TypeError):
            return APIResponse.bad_request("Log ID must be an integer")

        log = self.usecase.get_log(log_id)
        return APIResponse.retrieve(ActivityLogSerializer(log).data)
