"""
Permission Check UseCase
Business logic for checking user permissions

Uses Django's optimized has_perm() under the hood for performance.
Django caches permissions after the first check, making subsequent checks very fast.
"""

from user.domain.ports.permission_port import PermissionCheckPort


class PermissionCheckUseCase:
    """UseCase for checking if users have permissions"""

    def __init__(self, permission_repo: PermissionCheckPort):
        self.permission_repo = permission_repo

    def user_has_permission(self, user_id: int, permission_code: str) -> bool:
        """
        Does this user's role grant this permission at all?

        Role -> permission is always Django's has_perm(). Whether the role's
        assignment covers a specific resource is a separate question,
        answered by user.services.scope_access.can_access when
        @require_permission declares scope=/scope_from_url= — this usecase is
        not involved in that half. See PermissionRepository.user_has_permission.

        Args:
            user_id: auth_user id.
            permission_code: bare codename, e.g. "user_can_view".
        """
        return self.permission_repo.user_has_permission(user_id, permission_code)


# NOTE: the wiring factory used to live here, but it imported the db layer,
# inverting the dependency arrow. It now lives in user/wiring.py — the domain
# layer must not know which repository implementation is in use.
