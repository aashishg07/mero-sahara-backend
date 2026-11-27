"""
Permission and Role Management Ports
Interfaces for permission checking and role management
"""

from abc import ABC, abstractmethod

from user.domain.entity.permission_entity import PermissionEntity, RoleEntity


class PermissionCheckPort(ABC):
    """Port for checking permissions"""

    @abstractmethod
    def get_user_roles(self, user_id: int) -> list[str]:
        """Get list of role names for a user"""
        pass

    @abstractmethod
    def role_has_permission(self, role_name: str, permission_code: str) -> bool:
        """Check if a role has a specific permission"""
        pass

    @abstractmethod
    def is_superuser(self, user_id: int) -> bool:
        """Check if user is superuser"""
        pass

    @abstractmethod
    def user_has_permission(self, user_id: int, permission_code: str) -> bool:
        """
        Does this user's role grant this permission at all?

        Superuser bypass aside, this is Django's has_perm() and nothing else.
        It does not know about scope — whether the role's assignment covers a
        *specific* resource is a separate, narrower question, asked only when
        @require_permission declares scope=/scope_from_url= and answered by
        user.services.scope_access.can_access.

        Args:
            user_id: auth_user id.
            permission_code: bare codename, e.g. "user_can_view".

        Returns:
            True if the user's role grants this permission.
        """
        pass


class PermissionManagementPort(ABC):
    """Port for managing permissions"""

    @abstractmethod
    def create_permission(self, permission: PermissionEntity) -> PermissionEntity:
        """Create a new permission"""
        pass

    @abstractmethod
    def get_permission(self, permission_code: str) -> PermissionEntity | None:
        """Get a permission by code"""
        pass

    @abstractmethod
    def get_permission_by_id(self, permission_id: int) -> PermissionEntity | None:
        """Get a permission by ID"""
        pass

    @abstractmethod
    def list_permissions(
        self, search: str | None = None, page: int = 1, page_size: int = 10
    ) -> dict:
        """List all permissions with pagination, optionally filtered by search term"""
        pass

    @abstractmethod
    def update_permission(self, permission_id: int, description: str) -> PermissionEntity:
        """Update a permission by ID"""
        pass

    @abstractmethod
    def delete_permission(self, permission_id: int) -> bool:
        """Delete a permission by ID"""
        pass


class RoleManagementPort(ABC):
    """Port for managing roles"""

    @abstractmethod
    def lookup_roles(self, search: str | None = None, page: int = 1, page_size: int = 10) -> dict:
        """
        Lean {id, label} page of roles for dropdowns.

        Used by: RoleManagementUseCase.lookup
        """
        pass

    @abstractmethod
    def create_role(self, role: RoleEntity) -> RoleEntity:
        """Create a new role"""
        pass

    @abstractmethod
    def get_role(self, role_name: str) -> RoleEntity | None:
        """Get a role by name"""
        pass

    @abstractmethod
    def get_role_by_id(self, role_id: int) -> RoleEntity | None:
        """Get a role by ID"""
        pass

    @abstractmethod
    def role_name_exists(self, name: str, exclude_id: int | None = None) -> bool:
        """Case-insensitive check for whether a role name is already taken"""
        pass

    @abstractmethod
    def list_roles(self, page: int = 1, page_size: int = 10) -> dict:
        """List all roles with pagination"""
        pass

    @abstractmethod
    def update_role(self, id: int, role: RoleEntity) -> RoleEntity:
        """Update a role"""
        pass

    @abstractmethod
    def assign_permissions_to_role(self, role_id: int, permission_codes: list[str]) -> RoleEntity:
        """Assign a set of permissions to a role by role ID"""
        pass

    @abstractmethod
    def delete_role(self, role_id: int) -> bool:
        """Delete a role by ID"""
        pass

    @abstractmethod
    def assign_role_to_user(
        self, user_id: int, role_id: int, scope_type: str = "global", scope_id: int | None = None
    ) -> bool:
        """
        Assign a user's role, syncing user.groups to exactly that one role.

        Args:
            scope_type: "global" (default) or a key of settings.RBAC_SCOPE_MODELS.
            scope_id: the entity's id when scope_type isn't "global"; ignored
                (forced to None) otherwise.
        """
        pass

    @abstractmethod
    def remove_role_from_user(self, user_id: int, role_id: int) -> bool:
        """Remove a user's role, clearing both UserRole and user.groups"""
        pass
