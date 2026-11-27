"""
Dependency wiring for the user module.

Composition root: the only place that knows both a use case and its concrete
repository. Keeping it out of ``user/domain/`` is what lets the domain layer
stay free of db-layer imports (rules/architecture.md).
"""

from user.db.repository.permission_repo import PermissionRepository
from user.domain.usecase.permission_check_usecase import PermissionCheckUseCase

# Cached because permission checks run on nearly every request via
# @require_permission, and the repository is stateless.
_check_usecase_instance = None


def get_permission_check_usecase() -> PermissionCheckUseCase:
    """Return the shared PermissionCheckUseCase, building it on first use."""
    global _check_usecase_instance
    if _check_usecase_instance is None:
        _check_usecase_instance = PermissionCheckUseCase(PermissionRepository())
    return _check_usecase_instance
