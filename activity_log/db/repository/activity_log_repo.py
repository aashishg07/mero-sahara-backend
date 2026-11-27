"""
Django ORM implementation of ActivityLogPort.
Infrastructure layer — framework-specific code lives here.
"""

from django.db.models import Q

from activity_log.domain.entity.activity_log_entity import ActivityLogEntity
from activity_log.domain.ports.activity_log_port import ActivityLogPort
from activity_log.models import ActivityLog
from common.utils import Paginator


class ActivityLogRepository(ActivityLogPort):
    """
    Django ORM implementation of ActivityLogPort.

    Converts between ActivityLogEntity and ActivityLog Django model.
    """

    def _to_entity(self, log: ActivityLog) -> ActivityLogEntity:
        """Convert ActivityLog model instance to ActivityLogEntity."""
        return ActivityLogEntity(
            id=log.id,
            user_id=log.user_id,
            user_username=log.user_username,
            action=log.action,
            message=log.message,
            before_data=log.before_data,
            current_data=log.current_data,
            created_at=log.created_at,
        )

    def create_log(self, log: ActivityLogEntity) -> ActivityLogEntity:
        """
        Persist an activity log entry to the database.

        Args:
            log: ActivityLogEntity to save

        Returns:
            Saved ActivityLogEntity with id and created_at populated
        """
        # Assign the FK by id. Fetching the User row first cost one SELECT on
        # every logged action — the hot path — and _to_entity only ever reads
        # user_id, so the instance was never used for anything.
        log_model = ActivityLog.objects.create(
            user_id=log.user_id,
            user_username=log.user_username,
            action=log.action,
            message=log.message,
            before_data=log.before_data,
            current_data=log.current_data,
        )
        return self._to_entity(log_model)

    def list_logs(
        self,
        search: str | None = None,
        action: str | None = None,
        user_id: int | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict:
        """
        Return paginated activity logs with optional filters.

        Excludes before_data/current_data from list results (large JSON fields).
        Use retrieve endpoint for full log detail.

        Args:
            search: Filter by action, message, or username (case-insensitive)
            action: Filter by exact action string
            user_id: Filter by user ID
            page: Page number (1-indexed)
            page_size: Items per page

        Returns:
            Paginated dict (links, total_pages, count, current_page, page_size, results)
        """
        queryset = ActivityLog.objects.values(
            "id", "user_id", "user_username", "action", "message", "created_at"
        )

        if search:
            # `action` is stored raw snake_case ("logout_user") while the UI
            # displays/lets users search the space-separated label ("Logout
            # User") — match against both forms so either input works.
            normalized_action = search.strip().lower().replace(" ", "_")
            queryset = queryset.filter(
                Q(action__icontains=search)
                | Q(action__icontains=normalized_action)
                | Q(message__icontains=search)
                | Q(user_username__icontains=search)
            )

        if action:
            queryset = queryset.filter(action=action)

        if user_id:
            queryset = queryset.filter(user_id=user_id)

        return Paginator.paginate_queryset(queryset, page, page_size)

    def get_log(self, log_id: int) -> ActivityLogEntity | None:
        """
        Retrieve a single activity log by ID.

        Args:
            log_id: ID of the log entry

        Returns:
            ActivityLogEntity if found, None otherwise
        """
        log = ActivityLog.objects.filter(id=log_id).first()
        return self._to_entity(log) if log else None
