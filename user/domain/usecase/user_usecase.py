"""
User Use Cases - Pure Business Logic
NO framework dependencies allowed here!
"""

from dataclasses import replace
from typing import Any

from common.exceptions import InternalServerException
from user.domain.entity.user_entity import UpdateUserProfileEntity, UserEntity, UserProfileEntity
from user.domain.error.errors import EmailAlreadyExistsError, UserAlreadyExistsException
from user.domain.ports.notification_port import NotificationServicePort
from user.domain.ports.user_port import UserRepositoryPort


class UserUseCase:
    """
    Pure business logic for user operations.

    Depends on ports (interfaces), not concrete implementations.
    Can be tested without any framework or database.
    """

    def __init__(
        self,
        user_repository: UserRepositoryPort,
        notification_service: NotificationServicePort,
        send_emails: bool = True,
        auth_repository=None,
        token_repository=None,
        base_set_password_url: str = "",
    ):
        """
        Initialize with dependencies injected.

        Args:
            user_repository: Implementation of UserRepositoryPort
            notification_service: Implementation of NotificationServicePort
            send_emails: Whether to send notification emails (for testing)
            auth_repository: AuthRepositoryPort — only needed by invite_user
            token_repository: PasswordResetTokenRepositoryPort — only needed
                by invite_user
            base_set_password_url: Frontend page the invite link points at —
                only needed by invite_user
        """
        self.user_repo = user_repository
        self.notification_service = notification_service
        self.send_emails = send_emails
        self.auth_repo = auth_repository
        self.token_repo = token_repository
        self.base_set_password_url = base_set_password_url

    def get_single_user_detail(self, user_id: int):
        """
        Get single user by ID.

        Used by: retrieve_user

        Args:
            user_id: ID of user to retrieve

        Returns:
            UserEntity if found, else None
        """
        return self.user_repo.get_single_user(user_id)

    def get_user_list(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
        include_deleted: bool = False,
    ) -> dict:
        """
        Get paginated list of user data with table fields (user_id, email, username, first_name, last_name, phone, gender, thumbnail, role_count, is_active, is_deleted).

        Args:
            search: Optional search term (username/email/first_name/user_id)
            page: Page number (1-indexed, default: 1)
            page_size: Number of items per page (default: 10)
            include_deleted: When True, includes soft-deleted profiles too
                (admin console only — see UserViewSet.user_list's permission gate)

        Returns:
            dict with pagination metadata and user data
        """
        return self.user_repo.get_user_list(
            search=search, page=page, page_size=page_size, include_deleted=include_deleted
        )

    def create_user(self, entity: UserEntity, image_file: Any = None) -> UserProfileEntity:
        """
        Create a new user with unique email/username.
        Sends welcome email as a side effect.

        Business Rules:
        - Email must be unique
        - Username must be unique
        - New accounts start inactive and must be activated via the emailed
          verification link before they can log in

        Args:
            entity: UserEntity with user data
            image_file: Optional uploaded profile image from the adapter layer

        Returns:
            Created UserProfileEntity with all data populated

        Raises:
            EmailAlreadyExistsError: If email already exists
            UserAlreadyExistsException: If username already exists
        """
        # Normalize before both the uniqueness check and storage — an email
        # differing only in case (e.g. "A@x.com" vs "a@x.com") is the same
        # account, and iexact alone wouldn't stop it being *stored* twice.
        entity = replace(entity, email=entity.email.strip().lower())

        # Check business constraints
        existing_user = self.user_repo.find_by_email(entity.email)
        if existing_user:
            raise EmailAlreadyExistsError()  # Use default message

        existing_user = self.user_repo.find_by_username(entity.username)
        if existing_user:
            raise UserAlreadyExistsException()  # Use default message

        # Force the account inactive regardless of what the caller passed:
        # UserEntity defaults is_active=True (correct for the read direction,
        # where repos build entities from existing rows), so registration has
        # to override it explicitly or every new account is usable without
        # ever verifying the email address. replace() because the entity is
        # frozen.
        entity = replace(entity, is_active=False)

        # Create user
        created_user = self.user_repo.create_user(entity)

        if image_file:
            self.user_repo.save_profile_image(created_user.id, image_file)

        # Side effect: send welcome email (if enabled)
        if self.send_emails:
            self.notification_service.send_welcome_email(created_user)

        # Return full profile entity
        return self.user_repo.get_single_user(created_user.id)

    def invite_user(self, entity: UserEntity, inviter_name: str | None = None):
        """
        Create an account on someone's behalf and email them a set-password link.

        Differs from create_user in three ways:
        - No password is supplied or generated. The account is saved with an
          unusable password, so nobody — including the administrator doing the
          inviting — ever knows a credential for it.
        - The email carries a single-use link to the frontend set-password
          page rather than a plain activation link.
        - Completing that form both sets the password and activates the
          account (see AuthUserUseCase.reset_password), so the invitee needs
          one click, not two.

        A password is never emailed on purpose: one sitting in a mailbox is
        searchable, synced across devices, valid indefinitely, and in practice
        rarely changed.

        Args:
            entity: UserEntity with the profile fields (password is ignored)
            inviter_name: Shown in the email as who created the account

        Returns:
            Created UserProfileEntity

        Raises:
            EmailAlreadyExistsError / UserAlreadyExistsException
        """
        if self.auth_repo is None or self.token_repo is None:
            raise InternalServerException(
                "invite_user needs auth_repository and token_repository injected"
            )

        # See create_user() — normalize before checking AND storing.
        entity = replace(entity, email=entity.email.strip().lower())

        if self.user_repo.find_by_email(entity.email):
            raise EmailAlreadyExistsError()
        if self.user_repo.find_by_username(entity.username):
            raise UserAlreadyExistsException()

        # Inactive, and with no password at all — the unusable password is
        # what marks this as "never set up" when the invitee completes the
        # set-password form.
        created_user = self.user_repo.create_user(replace(entity, is_active=False))
        self.auth_repo.set_unusable_password(created_user.id)

        token = self.token_repo.generate_reset_token(created_user.id)
        self.token_repo.create_token(created_user.id, token)
        uid = self.token_repo.encode_uid(created_user.id)
        set_password_link = f"{self.base_set_password_url}/{uid}/{token}/"

        if self.send_emails:
            self.notification_service.send_account_invite_email(
                email=created_user.email,
                username=created_user.username,
                set_password_link=set_password_link,
                inviter_name=inviter_name,
            )

        return self.user_repo.get_single_user(created_user.id)

    def delete_user(self, user_id: int) -> None:
        """
        Soft delete user by ID (reversible).

        Also invalidates any outstanding password reset/invite token, so a
        stale link can't be used to set a password on (and reactivate) the
        deleted account.

        Args:
            user_id: ID of user to delete
        """
        self.user_repo.delete_user(user_id)
        if self.token_repo is not None:
            self.token_repo.delete_all_tokens_for_user(user_id)

    def restore_user(self, user_id: int) -> UserProfileEntity | None:
        """
        Restore a soft-deleted user.

        Business Rules:
        - User must exist (even if deleted)
        - Restoration sets is_deleted=False
        - User becomes visible in normal queries again

        Args:
            user_id: ID of user to restore

        Returns:
            UserProfileEntity if restored

        Raises:
            UserProfileNotFoundException: If user not found
        """
        return self.user_repo.restore_user(user_id)

    def deactivate_user(self, user_id: int) -> UserProfileEntity:
        """
        Deactivate a user by ID without deleting it.

        Business Rules:
        - User must exist and not be soft-deleted
        - Sets is_active=False; is_deleted stays untouched, so the user
          remains visible in the normal (non-deleted) user list
        - Reversible via activate_user

        Args:
            user_id: ID of user to deactivate

        Returns:
            UserProfileEntity

        Raises:
            UserProfileNotFoundException: If user not found
        """
        return self.user_repo.deactivate_user(user_id)

    def activate_user(self, user_id: int) -> UserProfileEntity:
        """
        Reactivate a user by ID previously deactivated via deactivate_user.

        Args:
            user_id: ID of user to activate

        Returns:
            UserProfileEntity

        Raises:
            UserProfileNotFoundException: If user not found
        """
        return self.user_repo.activate_user(user_id)

    def get_role_assignment(self, user_id: int) -> dict | None:
        """
        Get a user's role assignment and scope.

        Used by: retrieve_user and me, to tell a client which role the user
        holds and where it applies.
        """
        return self.user_repo.get_role_assignment(user_id)

    def lookup_users(self, search: str | None = None, page: int = 1, page_size: int = 10) -> dict:
        """
        Lean {id, label} page of users, for pickers.

        Used by: UserViewSet.lookup
        """
        return self.user_repo.lookup(search=search, page=page, page_size=page_size)

    def get_deleted_users(
        self, search: str | None = None, page: int = 1, page_size: int = 10
    ) -> dict:
        """
        Get paginated soft-deleted users for admin recovery.

        Args:
            search: Optional search term for filtering
            page: Page number (1-indexed, default: 1)
            page_size: Number of items per page (default: 10)

        Returns:
            dict with pagination metadata and deleted user profiles
        """
        return self.user_repo.get_deleted_users(search=search, page=page, page_size=page_size)

    def hard_delete_user(self, user_id: int) -> None:
        """
        Permanently delete user by ID (IRREVERSIBLE).

        Business Rules:
        - This operation is permanent and cannot be undone
        - Should only be used for GDPR compliance, data cleanup, or security
        - Requires admin privileges (enforced at API layer)

        WARNING: This completely removes the user from the database.
        Use soft delete (delete_user) for reversible deletion.

        Args:
            user_id: ID of user to permanently delete

        Raises:
            UserProfileNotFoundException: If user profile not found
        """
        return self.user_repo.hard_delete_user(user_id)

    def update_user_profile(
        self, user_id: int, entity: UpdateUserProfileEntity, image_file: Any = None
    ) -> UserProfileEntity:
        """
        Update user profile data.

        Args:
            user_id: ID of user to update
            entity: UpdateUserProfileEntity containing data to update
            image_file: Optional uploaded profile image

        Returns:
            Updated UserProfileEntity

        Raises:
            UserProfileNotFoundException: If user profile not found
        """
        return self.user_repo.update_user_profile(user_id, entity, image_file)

    def delete_profile_image(self, user_id: int) -> None:
        """
        Delete user profile image and thumbnail.

        Args:
            user_id: ID of user to update
        """
        return self.user_repo.delete_profile_image(user_id)
