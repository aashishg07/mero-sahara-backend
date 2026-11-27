"""
Activity Log Use Cases - Pure Business Logic.
NO framework dependencies allowed here.
"""

from datetime import UTC, datetime
from typing import Any

from activity_log.domain.entity.activity_log_entity import ActivityLogEntity
from activity_log.domain.error.errors import ActivityLogNotFoundException
from activity_log.domain.ports.activity_log_port import ActivityLogPort


class ActivityLogUseCase:
    """
    Business logic for activity logging operations.

    Records user actions with before/after data and auto-generates
    human-readable messages when none is provided.
    """

    def __init__(self, activity_log_repo: ActivityLogPort):
        """
        Args:
            activity_log_repo: Implementation of ActivityLogPort
        """
        self.activity_log_repo = activity_log_repo

    def create_log(
        self,
        user_id: int | None,
        user_username: str,
        action: str,
        before_data: dict[str, Any] | None = None,
        current_data: dict[str, Any] | None = None,
        message: str = "",
    ) -> ActivityLogEntity:
        """
        Create and persist an activity log entry.

        Auto-generates a message from action + user if none provided.

        Args:
            user_id: ID of the user performing the action
            user_username: Username of the user performing the action
            action: Action string (e.g. 'login_user', 'update_profile')
            before_data: State before the action (optional)
            current_data: State after the action (optional)
            message: Custom message; auto-generated if empty

        Returns:
            Saved ActivityLogEntity
        """
        created_at = datetime.now(UTC)

        log = ActivityLogEntity(
            user_id=user_id,
            user_username=user_username,
            action=action,
            before_data=before_data,
            current_data=current_data,
            message=message
            or self.generate_message(
                action=action,
                user_username=user_username,
                created_at=created_at,
                before_data=before_data,
                current_data=current_data,
            ),
            created_at=created_at,
        )
        return self.activity_log_repo.create_log(log)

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

        Args:
            search: Search term across action, message, username
            action: Filter by exact action string
            user_id: Filter by user ID
            page: Page number (1-indexed)
            page_size: Items per page

        Returns:
            Paginated dict (links, total_pages, count, current_page, page_size, results)
        """
        return self.activity_log_repo.list_logs(
            search=search,
            action=action,
            user_id=user_id,
            page=page,
            page_size=page_size,
        )

    def get_log(self, log_id: int) -> ActivityLogEntity:
        """
        Retrieve a single activity log by ID.

        Args:
            log_id: ID of the log entry

        Returns:
            ActivityLogEntity

        Raises:
            ActivityLogNotFoundException: If log is not found
        """
        log = self.activity_log_repo.get_log(log_id)
        if not log:
            raise ActivityLogNotFoundException()
        return log

    @staticmethod
    def generate_message(
        action: str,
        user_username: str,
        created_at: datetime,
        before_data: dict[str, Any] | None = None,
        current_data: dict[str, Any] | None = None,
    ) -> str:
        """
        Auto-generate a human-readable log message from action context.

        Handles common action prefixes: login, update, create, register, assign.
        Falls back to a generic message for unrecognized actions.

        Args:
            action: Action string
            user_username: Username of actor
            created_at: Timestamp of the action
            before_data: State before action (used in update messages)
            current_data: State after action (used in update messages)

        Returns:
            Human-readable log message string
        """
        timestamp = created_at.strftime("%Y-%m-%d %H:%M:%S")
        username = user_username or "system"
        if action == "login_user":
            return f"User {username} logged in at {timestamp}"

        if action.startswith("update") and before_data is not None and current_data is not None:
            return f"User {username} updated {action.replace('_', ' ')} from {before_data} to {current_data} at {timestamp}"

        if action.startswith("create"):
            return f"User {username} created {action.replace('_', ' ')} at {timestamp}"

        if action.startswith("register"):
            return f"User {username} registered at {timestamp}"

        if action.startswith("assign"):
            return f"User {username} performed {action.replace('_', ' ')} at {timestamp}"

        return f"User {username} performed {action.replace('_', ' ')} at {timestamp}"
