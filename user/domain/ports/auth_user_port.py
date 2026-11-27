"""
Authentication Port Interfaces

Defines contracts for authentication operations.
Any implementation (Django, FastAPI, etc.) must provide these methods.
"""

from abc import ABC, abstractmethod

from user.domain.entity.auth_user_entity import (
    AuthTokens,
    PasswordResetTokenEntity,
)
from user.domain.entity.user_entity import UserEntity


class AuthRepositoryPort(ABC):
    """
    Port for authentication and password operations.

    Implementations must provide user lookup, password verification,
    token generation, and password management.
    """

    @abstractmethod
    def find_by_identifier(self, identifier: str) -> UserEntity | None:
        """
        Find user by username or email.

        Args:
            identifier: Username or email (case-insensitive)

        Returns:
            UserEntity if found, None otherwise
        """
        pass

    @abstractmethod
    def verify_password(self, user_id: int, password: str) -> bool:
        """
        Verify password for a user.

        Args:
            user_id: User's ID
            password: Plain text password to verify

        Returns:
            True if password matches, False otherwise
        """
        pass

    @abstractmethod
    def generate_tokens(self, user_id: int) -> AuthTokens:
        """
        Generate JWT token pair for authenticated user.

        Args:
            user_id: User's ID

        Returns:
            AuthTokens containing access and refresh tokens
        """
        pass

    @abstractmethod
    def update_last_login(self, user_id: int) -> None:
        """
        Update user's last login timestamp.

        Args:
            user_id: User's ID
        """
        pass

    @abstractmethod
    def get_user_by_id(self, user_id: int) -> UserEntity | None:
        """
        Get user entity by ID.

        Args:
            user_id: User's ID

        Returns:
            UserEntity if found, None otherwise
        """
        pass

    @abstractmethod
    def set_password(self, user_id: int, new_password: str) -> None:
        """
        Set new password for user (hashed).

        Args:
            user_id: User's ID
            new_password: Plain text password (will be hashed)
        """
        pass

    @abstractmethod
    def has_usable_password(self, user_id: int) -> bool:
        """
        Whether the account has a password set at all.

        False only for accounts created by the admin invite flow, which are
        saved with an unusable password until the invitee chooses one. That
        makes it a precise, migration-free marker for "this account has never
        been set up" — used by reset_password to decide whether completing the
        form should also activate the account.

        Args:
            user_id: User's ID

        Returns:
            True if a usable password is set, False otherwise (including when
            the user does not exist)
        """
        pass

    @abstractmethod
    def set_unusable_password(self, user_id: int) -> None:
        """
        Mark the account as having no password (admin invite flow).

        The invitee sets a real one via the emailed single-use link. Nobody —
        not even the administrator who created the account — ever knows it.

        Args:
            user_id: User's ID
        """
        pass

    @abstractmethod
    def activate_user(self, user_id: int) -> None:
        """
        Activate user account.

        Args:
            user_id: User's ID
        """
        pass

    @abstractmethod
    def is_profile_deleted(self, user_id: int) -> bool:
        """
        Whether the user's profile has been soft-deleted.

        Distinct from `is_active=False`, which is also true for an invited
        account that has never completed set-password — that state must
        still be allowed to complete a reset, while a soft-deleted one must
        not.

        Args:
            user_id: User's ID

        Returns:
            True if the profile exists and is soft-deleted, False otherwise
            (including when no profile exists)
        """
        pass


class PasswordResetTokenRepositoryPort(ABC):
    """
    Port for password reset token operations.
    """

    @abstractmethod
    def create_token(self, user_id: int, token: str) -> PasswordResetTokenEntity:
        """
        Create a password reset token.

        Args:
            user_id: User's ID
            token: Reset token string

        Returns:
            PasswordResetTokenEntity
        """
        pass

    @abstractmethod
    def get_token(self, user_id: int, token: str) -> PasswordResetTokenEntity | None:
        """
        Retrieve a password reset token.

        Args:
            user_id: User's ID
            token: Reset token string

        Returns:
            PasswordResetTokenEntity if found, None otherwise
        """
        pass

    @abstractmethod
    def is_expired(self, token_entity: PasswordResetTokenEntity) -> bool:
        """
        Check if token is expired.

        Args:
            token_entity: Token to check

        Returns:
            True if expired, False otherwise
        """
        pass

    @abstractmethod
    def delete_token(self, user_id: int, token: str) -> None:
        """
        Delete a password reset token.

        Args:
            user_id: User's ID
            token: Reset token string
        """
        pass

    @abstractmethod
    def delete_all_tokens_for_user(self, user_id: int) -> None:
        """
        Delete every outstanding password reset token for a user.

        Called when a user is soft-deleted, so a stale invite/reset link
        can't be used to set a password on (and reactivate) the account.

        Args:
            user_id: User's ID
        """
        pass

    @abstractmethod
    def generate_reset_token(self, user_id: int) -> str:
        """
        Generate a secure reset token for user.

        Args:
            user_id: User's ID

        Returns:
            Token string
        """
        pass

    @abstractmethod
    def verify_activation_token(self, user_id: int, token: str) -> bool:
        """
        Check an account-activation token against the user it claims to be for.

        Lives on the port for the same reason as encode_uid: the signing and
        comparison are framework concerns, and keeping them here is what lets
        activate_user validate a token without importing Django.

        Args:
            user_id: User's ID, already decoded from the URL's uidb64
            token: Activation token taken from the URL

        Returns:
            True if the token is valid for this user, False otherwise
            (including when the user does not exist)
        """
        pass

    @abstractmethod
    def encode_uid(self, user_id: int) -> str:
        """
        Encode a user ID for embedding in a reset/activation URL.

        Lives on the port because the encoding is a framework concern; keeping
        it here is what allows the use case to avoid importing Django.

        Args:
            user_id: User's ID

        Returns:
            URL-safe encoded string
        """
        pass

    @abstractmethod
    def decode_uid(self, uidb64: str) -> int:
        """
        Decode a URL-encoded user ID.

        Args:
            uidb64: Encoded value taken from the URL

        Returns:
            The decoded user ID

        Raises:
            InvalidResetLinkException: If the value is malformed
        """
        pass


class TokenServicePort(ABC):
    """
    Port for JWT token operations (refresh, validation).
    """

    @abstractmethod
    def validate_refresh_token(self, token_str: str) -> bool:
        """
        Validate a refresh token.

        Args:
            token_str: Refresh token string

        Returns:
            True if valid, False otherwise
        """
        pass

    @abstractmethod
    def create_access_token_from_refresh(self, refresh_token: str) -> str:
        """
        Create new access token from refresh token.

        Args:
            refresh_token: Valid refresh token

        Returns:
            New access token string
        """
        pass
