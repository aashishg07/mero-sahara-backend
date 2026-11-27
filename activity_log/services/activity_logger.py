"""
Activity Logger Service - Convenience wrapper for activity log creation.

Provides a single create_log() function that views and services can call
without wiring up the usecase and repository manually.
"""

from typing import Any

from activity_log.db.repository.activity_log_repo import ActivityLogRepository
from activity_log.domain.usecase.activity_log_usecase import ActivityLogUseCase

# Initialize UseCase with default repository (DI at module level for convenience)
_usecase = ActivityLogUseCase(ActivityLogRepository())


def create_log(
    user,
    action: str,
    before_data: dict[str, Any] | None = None,
    current_data: dict[str, Any] | None = None,
    message: str = "",
    user_id: int | None = None,
):
    """
    Create and persist an activity log entry.

    Convenience function that uses the default UseCase instance.
    Handles framework -> domain boundary conversion for the user object.

    Args:
        user: Django User instance (``.id`` is the User pk), or None
        action: Action string (e.g. 'login_user', 'update_profile', 'create_role')
        before_data: Serialized state before the action (optional)
        current_data: Serialized state after the action (optional)
        message: Custom log message; auto-generated from action if empty
        user_id: Explicit User pk. REQUIRED when `user` is a domain entity
            rather than a Django User — e.g. UserProfileEntity carries the
            profile row id in `.id` and the User pk in `.user`, so relying on
            `.id` would attribute the log to the wrong user.

    Returns:
        Saved ActivityLogEntity
    """
    if user_id is None:
        user_id = getattr(user, "id", None)
    user_username = getattr(user, "username", "") or "system"

    return _usecase.create_log(
        user_id=user_id,
        user_username=user_username,
        action=action,
        before_data=before_data,
        current_data=current_data,
        message=message,
    )
