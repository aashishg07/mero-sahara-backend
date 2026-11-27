"""
Repository Port (Interface) for activity log operations.

Defines the contract that any activity log repository must implement.
"""

from abc import ABC, abstractmethod

from activity_log.domain.entity.activity_log_entity import ActivityLogEntity


class ActivityLogPort(ABC):
    """
    Interface for activity log data access operations.

    Any implementation (Django ORM, MongoDB, etc.) must provide these methods.
    """

    @abstractmethod
    def create_log(self, log: ActivityLogEntity) -> ActivityLogEntity:
        """
        Persist an activity log entry.

        Args:
            log: ActivityLogEntity to save

        Returns:
            Saved ActivityLogEntity with id and created_at populated
        """
        pass

    @abstractmethod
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
            search: Filter by action, message, or username
            action: Filter by exact action string
            user_id: Filter by user ID
            page: Page number (1-indexed)
            page_size: Items per page

        Returns:
            Paginated dict (links, total_pages, count, current_page, page_size, results)
        """
        pass

    @abstractmethod
    def get_log(self, log_id: int) -> ActivityLogEntity | None:
        """
        Retrieve a single activity log by ID.

        Args:
            log_id: ID of the log entry

        Returns:
            ActivityLogEntity if found, None otherwise
        """
        pass
