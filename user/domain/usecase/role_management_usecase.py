"""
Role Management UseCase
Business logic for managing roles and role assignments with entity validation
"""

from common.exceptions import AlreadyExistsException, ObjectNotFoundException
from user.domain.entity.permission_entity import RoleEntity, RoleWithPermissionsEntity
from user.domain.ports.permission_port import RoleManagementPort


class RoleManagementUseCase:
    """UseCase for managing roles and role-user assignments with validation"""

    def __init__(self, role_repo: RoleManagementPort):
        self.role_repo = role_repo

    def lookup(self, search: str | None = None, page: int = 1, page_size: int = 10) -> dict:
        """Lean {id, label} page of roles, for pickers."""
        return self.role_repo.lookup_roles(search=search, page=page, page_size=page_size)

    def create_role(self, name: str, description: str) -> RoleEntity:
        """
        Create a new role.

        Entity validation happens automatically via __post_init__.

        Args:
            name: Role name
            description: Role description

        Returns:
            RoleEntity: Created role

        Raises:
            ValidationException: If role data is invalid
            AlreadyExistsException: If role name already exists
        """
        # Create entity (validation raises ValidationException itself)
        role = RoleEntity(name=name, description=description)

        # Case-insensitive: "Editor" and "editor" are the same role name.
        if self.role_repo.role_name_exists(name):
            raise AlreadyExistsException(f"Role '{name}' already exists")

        return self.role_repo.create_role(role)

    def get_role(self, id: int) -> RoleEntity | None:
        """
        Get a role by ID.

        Args:
            id: ID of the role

        Returns:
            Optional[RoleEntity]: Role if found, None otherwise
        """
        return self.role_repo.get_role_by_id(id)

    def list_all_roles(self, page: int = 1, page_size: int = 10) -> dict:
        """
        List all available roles with pagination.

        Returns:
            dict: Paginated roles data
        """
        return self.role_repo.list_roles(page=page, page_size=page_size)

    def assign_permissions_to_role(self, role_id: int, permission_codes: list[str]) -> RoleEntity:
        """
        Assign permissions to a role by role ID.

        This replaces the role's current permission set with the provided list.

        Args:
            role_id: ID of the role to update
            permission_codes: Permission codes to assign

        Returns:
            RoleEntity: Updated role with permissions

        Raises:
            ValidationException: If permission codes are invalid
            ObjectNotFoundException: If role not found
        """
        existing = self.role_repo.get_role_by_id(role_id)
        if not existing:
            raise ObjectNotFoundException(f"Role with ID '{role_id}' not found")

        RoleWithPermissionsEntity(
            id=existing.id,
            name=existing.name,
            description=existing.description,
            permission_codes=permission_codes,
        )

        return self.role_repo.assign_permissions_to_role(role_id, permission_codes)

    def update_role(
        self, id: int, description: str | None = None, name: str | None = None
    ) -> RoleEntity:
        """
        Update a role's name and/or description.

        A PATCH omits whatever the client didn't change (see pickDirtyFields
        on the frontend) — None means "leave this field as it is", not
        "clear it", for both name and description.

        Args:
            id: ID of the role to update
            description: New description, or None to keep the current one
            name: New name, or None to keep the current name

        Returns:
            RoleEntity: Updated role

        Raises:
            ValidationException: If role data is invalid
            ObjectNotFoundException: If role not found
            AlreadyExistsException: If renaming to a name another role already has
        """
        # Verify role exists
        existing = self.role_repo.get_role_by_id(id)
        if not existing:
            raise ObjectNotFoundException(f"Role with ID '{id}' not found")

        new_name = name if name is not None else existing.name
        new_description = description if description is not None else existing.description
        if new_name.lower() != existing.name.lower() and self.role_repo.role_name_exists(
            new_name, exclude_id=id
        ):
            raise AlreadyExistsException(f"Role '{new_name}' already exists")

        # Create entity with updated data (validation raises ValidationException)
        role = RoleEntity(name=new_name, description=new_description)

        return self.role_repo.update_role(id, role)

    def delete_role(self, role_id: int) -> bool:
        """
        Delete a role by ID.

        Args:
            role_id: ID of the role to delete

        Returns:
            bool: True if deleted, False if not found
        """
        return self.role_repo.delete_role(role_id)

    def add_permission_to_role(self, role_name: str, permission_code: str) -> RoleEntity:
        """
        Add a single permission to a role.

        Uses entity business logic method (RoleEntity.add_permission).

        Args:
            role_name: Name of the role
            permission_code: Permission code to add

        Returns:
            RoleEntity: Updated role

        Raises:
            ObjectNotFoundException: If role not found
            ValidationException: If permission code format is invalid
        """
        # Get existing role
        role = self.role_repo.get_role(role_name)
        if not role:
            raise ObjectNotFoundException(f"Role '{role_name}' not found")

        # Use entity business logic to add permission
        role.add_permission(permission_code)

        # Persist updated role
        return self.role_repo.update_role(role.id, role)

    def remove_permission_from_role(self, role_name: str, permission_code: str) -> RoleEntity:
        """
        Remove a single permission from a role.

        Uses entity business logic method (RoleEntity.remove_permission).

        Args:
            role_name: Name of the role
            permission_code: Permission code to remove

        Returns:
            RoleEntity: Updated role

        Raises:
            ObjectNotFoundException: If role not found
        """
        # Get existing role
        role = self.role_repo.get_role(role_name)
        if not role:
            raise ObjectNotFoundException(f"Role '{role_name}' not found")

        # Use entity business logic to remove permission
        role.remove_permission(permission_code)

        # Persist updated role
        return self.role_repo.update_role(role.id, role)

    def assign_role_to_user(
        self, user_id: int, role_id: int, scope_type: str = "global", scope_id: int | None = None
    ) -> bool:
        """
        Assign a user's role, replacing any previous assignment.

        Args:
            user_id: ID of the user
            role_id: ID of the role to assign
            scope_type: "global" (default) or a key of settings.RBAC_SCOPE_MODELS
            scope_id: the entity's id when scope_type isn't "global"

        Returns:
            bool: True if successful, False if user, role, or scope entity not found
        """
        return self.role_repo.assign_role_to_user(user_id, role_id, scope_type, scope_id)

    def remove_role_from_user(self, user_id: int, role_id: int) -> bool:
        """
        Remove a role from a user.

        Args:
            user_id: ID of the user
            role_id: ID of the role to remove

        Returns:
            bool: True if successful, False if user or role not found
        """
        return self.role_repo.remove_role_from_user(user_id, role_id)
