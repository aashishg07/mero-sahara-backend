"""
UserRole Repository Port
Interface for scoped role assignment and management
"""

from abc import ABC, abstractmethod

from user.domain.entity.permission_entity import UserRoleEntity


class UserRoleRepositoryPort(ABC):
    """Port for managing user role assignments in scopes"""

    @abstractmethod
    def exists(self, entity: UserRoleEntity) -> bool:
        """
        Check if user already has this role in this scope.

        Args:
            entity: UserRoleEntity to check

        Returns:
            bool: True if the role assignment already exists
        """
        pass

    @abstractmethod
    def create(self, entity: UserRoleEntity) -> UserRoleEntity:
        """
        Create new user role assignment in a scope.

        Args:
            entity: UserRoleEntity to create

        Returns:
            UserRoleEntity: Created entity with id and timestamps

        Raises:
            ObjectNotFoundException: If the user, role or scope_type is unknown
        """
        pass

    @abstractmethod
    def find_by_user_and_scope(
        self, user_id: int, scope_type: str, scope_id: int | None
    ) -> list[UserRoleEntity]:
        """
        Find the user's role assigned at exactly this scope.

        Exact match, not reachability: a role that *may act* here through
        user.services.scope_access.can_access is not returned unless it is
        assigned exactly here. That question belongs to the permission check.

        Args:
            user_id: ID of the user
            scope_type: "global" or a key of settings.RBAC_SCOPE_MODELS
            scope_id: the entity's id, or None for scope_type "global"

        Returns:
            List[UserRoleEntity]: The assignment, or empty
        """
        pass

    @abstractmethod
    def delete(self, user_id: int, role_id: int, scope_type: str, scope_id: int | None) -> bool:
        """
        Remove role from user at this scope.

        Args:
            user_id: ID of the user
            role_id: ID of the role
            scope_type: "global" or a key of settings.RBAC_SCOPE_MODELS
            scope_id: the entity's id, or None for scope_type "global"

        Returns:
            bool: True if role was removed, False if not found
        """
        pass

    @abstractmethod
    def get_scope_users_with_roles(
        self, scope_type: str, scope_id: int | None
    ) -> list[UserRoleEntity]:
        """
        Get all users assigned directly at this scope.

        Args:
            scope_type: "global" or a key of settings.RBAC_SCOPE_MODELS
            scope_id: the entity's id, or None for scope_type "global"

        Returns:
            List[UserRoleEntity]: List of all role assignments at the scope
        """
        pass
