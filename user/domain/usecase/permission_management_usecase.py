"""
Permission Management UseCase
Business logic for managing permissions with entity validation
"""

from common.exceptions import AlreadyExistsException, ValidationException
from user.domain.entity.permission_entity import PermissionEntity
from user.domain.ports.permission_port import PermissionManagementPort


class PermissionManagementUseCase:
    """UseCase for managing permissions with validation"""

    def __init__(self, permission_repo: PermissionManagementPort):
        self.permission_repo = permission_repo

    def create_permission(self, code: str, description: str) -> PermissionEntity:
        """
        Create a new permission.

        Entity validation happens automatically via __post_init__.

        Args:
            code: Permission code in format 'module.action'
            description: Human-readable description

        Returns:
            PermissionEntity: Created permission

        Raises:
            ValidationException: If code format or description is invalid
            AlreadyExistsException: If permission code already exists
        """
        # Create entity (validation raises ValidationException itself)
        permission = PermissionEntity(code=code, description=description)

        # Check if permission already exists
        existing = self.permission_repo.get_permission(code)
        if existing:
            raise AlreadyExistsException(f"Permission '{code}' already exists")

        return self.permission_repo.create_permission(permission)

    def get_permission(self, permission_id: int) -> PermissionEntity | None:
        """
        Get a permission by ID.

        Args:
            permission_id: Permission ID to retrieve

        Returns:
            Optional[PermissionEntity]: Permission if found, None otherwise
        """
        return self.permission_repo.get_permission_by_id(permission_id)

    def list_all_permissions(
        self, search: str | None = None, page: int = 1, page_size: int = 10
    ) -> dict:
        """
        List all available permissions with pagination.

        Returns:
            dict: Paginated permissions data
        """
        return self.permission_repo.list_permissions(search=search, page=page, page_size=page_size)

    def update_permission(self, permission_id: int, description: str) -> PermissionEntity:
        """
        Update a permission's description.

        Note: Permission code cannot be changed.

        Args:
            permission_id: ID of permission to update
            description: New description

        Returns:
            PermissionEntity: Updated permission

        Raises:
            ValidationException: If description is invalid
            ObjectNotFoundException: If permission not found (from repository)
        """
        if not description or not description.strip():
            raise ValidationException("Permission description cannot be empty")

        if len(description) > 255:
            raise ValidationException("Permission description too long (max 255 chars)")

        return self.permission_repo.update_permission(permission_id, description)

    def delete_permission(self, permission_id: int) -> bool:
        """
        Delete a permission by ID.

        Args:
            permission_id: ID of permission to delete

        Returns:
            bool: True if deleted, False if not found
        """
        return self.permission_repo.delete_permission(permission_id)
