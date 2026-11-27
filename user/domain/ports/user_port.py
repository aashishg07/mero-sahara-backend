"""
Repository Port (Interface) for User operations.

Defines the contract that any user repository must implement.
This interface matches exactly what UserUseCase needs.
No implementation details - just the interface.
"""

from abc import ABC, abstractmethod
from typing import Any

from user.domain.entity.user_entity import UpdateUserProfileEntity, UserEntity, UserProfileEntity


class UserRepositoryPort(ABC):
    """
    Interface for user data access operations.

    Any implementation (Django ORM, SQLAlchemy, MongoDB, etc.)
    must provide these methods.

    This is an interface — it defines WHAT operations are needed, not HOW
    they are implemented.
    """

    @abstractmethod
    def find_by_email(self, email: str) -> UserEntity | None:
        """
        Find user by email address.

        Used by: create_user (to check uniqueness)

        Args:
            email: Email address to search for

        Returns:
            UserEntity if found, None otherwise
        """
        pass

    @abstractmethod
    def find_by_username(self, username: str) -> UserEntity | None:
        """
        Find user by username.

        Used by: create_user (to check uniqueness)

        Args:
            username: Username to search for

        Returns:
            UserEntity if found, None otherwise
        """
        pass

    @abstractmethod
    def create_user(self, entity: UserEntity) -> UserEntity:
        """
        Create a new user in the database.

        Used by: create_user

        Args:
            entity: UserEntity with user data

        Returns:
            UserEntity with id populated

        Note: Uniqueness checks happen in use case layer
        """
        pass

    @abstractmethod
    def save_profile_image(self, user_id: int, image_file: Any) -> UserProfileEntity | None:
        """
        Save a profile image for an existing user profile.

        Used by: create_user

        Args:
            user_id: ID of the user whose profile should be updated
            image_file: Uploaded file object from the adapter layer

        Returns:
            Updated UserProfileEntity if saved, else None
        """
        pass

    @abstractmethod
    def get_single_user(self, user_id: int) -> UserProfileEntity | None:
        """
        Get a single user by ID.

        Used by: get_single_user_detail

        Args:
            user_id: ID of the user to retrieve

        Returns:
            UserProfileEntity if found, else None
        """
        pass

    @abstractmethod
    def get_user_list(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
        include_deleted: bool = False,
    ) -> dict:
        """
        Get paginated list of user data with table fields (user_id, email, username, first_name, last_name, phone, gender, thumbnail, role_count, is_active, is_deleted).

        Used by: get_user_list

        Args:
            search: Optional search term for filtering (username/email/first_name/user_id)
            page: Page number (default: 1)
            page_size: Number of items per page (default: 10)
            include_deleted: When True, includes soft-deleted profiles too

        Returns:
            dict with pagination metadata and user data
        """
        pass

    @abstractmethod
    def delete_user(self, user_id: int) -> None:
        """
        Soft delete user by ID (reversible).

        Used by: delete_user

        Args:
            user_id: ID of user to delete
        """
        pass

    @abstractmethod
    def restore_user(self, user_id: int) -> UserProfileEntity | None:
        """
        Restore a soft-deleted user by ID.

        Used by: restore_user

        Args:
            user_id: ID of user to restore

        Returns:
            UserProfileEntity if restored, None if user not found

        Raises:
            UserProfileNotFoundException: If user profile not found
        """
        pass

    @abstractmethod
    def deactivate_user(self, user_id: int) -> UserProfileEntity:
        """
        Deactivate a user by ID without deleting it (reversible).

        Used by: deactivate_user

        Args:
            user_id: ID of user to deactivate

        Returns:
            UserProfileEntity

        Raises:
            UserProfileNotFoundException: If user profile not found
        """
        pass

    @abstractmethod
    def activate_user(self, user_id: int) -> UserProfileEntity:
        """
        Reactivate a previously-deactivated user by ID.

        Used by: activate_user

        Args:
            user_id: ID of user to activate

        Returns:
            UserProfileEntity

        Raises:
            UserProfileNotFoundException: If user profile not found
        """
        pass

    @abstractmethod
    def get_role_assignment(self, user_id: int) -> dict | None:
        """
        Get the user's role assignment and its scope, or None if unassigned.

        Used by: get_role_assignment

        Returns:
            dict with role_id, role_name, scope_type, scope_id, is_global —
            or None when the user holds no role.
        """
        pass

    @abstractmethod
    def lookup(self, search: str | None = None, page: int = 1, page_size: int = 10) -> dict:
        """
        Lean {id, label} page of users for dropdowns.

        Used by: lookup_users

        Returns:
            Pagination envelope whose `results` are {id, label} rows.
        """
        pass

    @abstractmethod
    def get_deleted_users(
        self, search: str | None = None, page: int = 1, page_size: int = 10
    ) -> dict:
        """
        Get paginated soft-deleted user profiles (for admin recovery).

        Used by: get_deleted_users

        Args:
            search: Optional search term for filtering
            page: Page number (1-indexed, default: 1)
            page_size: Number of items per page (default: 10)

        Returns:
            dict with pagination metadata and deleted user data (matches CustomPagination format)
        """
        pass

    @abstractmethod
    def hard_delete_user(self, user_id: int) -> None:
        """
        Permanently delete user by ID (IRREVERSIBLE).

        Used by: hard_delete_user

        WARNING: This permanently removes the user from the database.
        Cannot be undone. Use with extreme caution.

        Args:
            user_id: ID of user to permanently delete

        Raises:
            UserProfileNotFoundException: If user profile not found
        """
        pass

    @abstractmethod
    def update_user_profile(
        self, user_id: int, entity: UpdateUserProfileEntity, image_file: Any = None
    ) -> UserProfileEntity:
        """
        Update user profile information.

        Args:
            user_id: ID of the user whose profile should be updated
            entity: Entity containing update data
            image_file: Optional uploaded file object for profile image

        Returns:
            Updated UserProfileEntity

        Raises:
            UserProfileNotFoundException: If user profile not found
        """
        pass

    @abstractmethod
    def delete_profile_image(self, user_id: int) -> None:
        """
        Delete the user's profile image and thumbnail.

        Args:
            user_id: ID of the user whose image should be deleted
        """
        pass
