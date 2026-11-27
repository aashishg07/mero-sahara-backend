"""
UserRole UseCase
Business logic for scoped user role assignment and management
"""

from common.exceptions import AlreadyExistsException
from user.domain.entity.permission_entity import UserRoleEntity
from user.domain.ports.user_role_port import UserRoleRepositoryPort


class UserRoleUseCase:
    """UseCase for managing user role assignments in scopes"""

    def __init__(self, repository: UserRoleRepositoryPort):
        self.repo = repository

    def assign_role_to_user(
        self, user_id: int, role_id: int, scope_type: str, scope_id: int | None
    ) -> UserRoleEntity:
        """
        Assign a user's role at a scope.

        A user holds one role, so assigning a *different* role replaces the
        previous one rather than adding to it. Re-assigning the same role at the
        same scope is rejected as a no-op conflict, which keeps the response
        honest about whether anything changed.

        Args:
            user_id: ID of the user
            role_id: ID of the role to assign
            scope_type: "global" or a key of settings.RBAC_SCOPE_MODELS
            scope_id: the entity's id, or None for scope_type "global"

        Returns:
            UserRoleEntity: The resulting role assignment

        Raises:
            AlreadyExistsException: If the user already holds this role here
            ObjectNotFoundException: If user, role, or scope entity not found
                (raised by the repo)
        """
        entity = UserRoleEntity(
            user_id=user_id, role_id=role_id, scope_type=scope_type, scope_id=scope_id
        )

        if self.repo.exists(entity):
            raise AlreadyExistsException(
                f"User {user_id} already has role ID '{role_id}' at this scope"
            )

        # Persist. The repo translates a missing user/role/scope entity into
        # ObjectNotFoundException, so no ORM exception surfaces here.
        return self.repo.create(entity)

    def remove_role_from_user(
        self, user_id: int, role_id: int, scope_type: str, scope_id: int | None
    ) -> bool:
        """
        Remove a user's role at a scope.

        Returns:
            bool: True if role was removed, False if not found
        """
        return self.repo.delete(user_id, role_id, scope_type, scope_id)

    def get_user_roles_in_scope(
        self, user_id: int, scope_type: str, scope_id: int | None
    ) -> list[UserRoleEntity]:
        """Get the role assigned to a user at exactly this scope."""
        return self.repo.find_by_user_and_scope(user_id, scope_type, scope_id)

    def get_scope_users_with_roles(
        self, scope_type: str, scope_id: int | None
    ) -> list[UserRoleEntity]:
        """Get all users assigned directly at this scope."""
        return self.repo.get_scope_users_with_roles(scope_type, scope_id)
