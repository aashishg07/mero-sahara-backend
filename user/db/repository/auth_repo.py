"""
Django ORM implementation of Authentication Ports.

This is the infrastructure layer - Django and framework code is allowed here!
Implements AuthRepositoryPort, PasswordResetTokenRepositoryPort, and TokenServicePort.
"""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.db.models import Q
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework_simplejwt.tokens import RefreshToken, TokenError

from user.domain.entity.auth_user_entity import AuthTokens, PasswordResetTokenEntity
from user.domain.entity.user_entity import UserEntity
from user.domain.error.errors import InvalidResetLinkException, UserNotFoundException
from user.domain.ports.auth_user_port import (
    AuthRepositoryPort,
    PasswordResetTokenRepositoryPort,
    TokenServicePort,
)
from user.models import PasswordResetToken, UserProfile
from user.services.token_generator import account_activation_token


class AuthRepo(AuthRepositoryPort):
    """
    Django ORM implementation of AuthRepositoryPort.

    Handles authentication operations: user lookup, password verification,
    token generation, and password management.
    """

    def _to_entity(self, user: User) -> UserEntity:
        """
        Convert Django User model to UserEntity.

        Args:
            user: Django User instance

        Returns:
            UserEntity
        """
        return UserEntity(
            id=user.pk,
            username=user.username,
            email=user.email,
            first_name=user.first_name or "",  # Empty string for backward compatibility
            last_name=user.last_name or "",  # Empty string for backward compatibility
            is_active=user.is_active,
            is_superuser=user.is_superuser,
            password=None,  # Never expose password
        )

    def find_by_identifier(self, identifier: str) -> UserEntity | None:
        """
        Find user by username or email (case-insensitive).

        Args:
            identifier: Username or email

        Returns:
            UserEntity if found, None otherwise
        """
        try:
            user = User.objects.get(Q(username__iexact=identifier) | Q(email__iexact=identifier))
            return self._to_entity(user)
        except User.DoesNotExist:
            return None

    def verify_password(self, user_id: int, password: str) -> bool:
        """
        Verify password for a user.

        Args:
            user_id: User's ID
            password: Plain text password to verify

        Returns:
            True if password matches, False otherwise
        """
        try:
            user = User.objects.get(id=user_id)
            return user.check_password(password)
        except User.DoesNotExist:
            return False

    def generate_tokens(self, user_id: int) -> AuthTokens:
        """
        Generate JWT token pair for authenticated user.

        Args:
            user_id: User's ID

        Returns:
            AuthTokens containing access and refresh tokens
        """
        user = User.objects.get(id=user_id)
        refresh = RefreshToken.for_user(user)

        return AuthTokens(
            access_token=str(refresh.access_token), refresh_token=str(refresh), token_type="Bearer"
        )

    def update_last_login(self, user_id: int) -> None:
        """
        Update user's last login timestamp.

        Args:
            user_id: User's ID
        """
        User.objects.filter(id=user_id).update(last_login=timezone.now())

    def get_user_by_id(self, user_id: int) -> UserEntity | None:
        """
        Get user entity by ID.

        Args:
            user_id: User's ID

        Returns:
            UserEntity if found, None otherwise
        """
        try:
            user = User.objects.get(id=user_id)
            return self._to_entity(user)
        except User.DoesNotExist:
            return None

    def set_password(self, user_id: int, new_password: str) -> None:
        """
        Set new password for user (automatically hashed by Django).

        Args:
            user_id: User's ID
            new_password: Plain text password (will be hashed)
        """
        user = User.objects.get(id=user_id)
        user.set_password(new_password)
        user.save(update_fields=["password"])

    def has_usable_password(self, user_id: int) -> bool:
        """
        Whether the account has a real password set.

        False for invite-created accounts until the invitee chooses one — see
        the port docstring for why that doubles as the "never set up" marker.
        """
        try:
            return User.objects.get(id=user_id).has_usable_password()
        except User.DoesNotExist:
            return False

    def set_unusable_password(self, user_id: int) -> None:
        """Save the account with no usable password (admin invite flow)."""
        user = User.objects.get(id=user_id)
        user.set_unusable_password()
        user.save(update_fields=["password"])

    def activate_user(self, user_id: int) -> None:
        """
        Activate user account.

        Args:
            user_id: User's ID
        """
        User.objects.filter(id=user_id).update(is_active=True)

    def is_profile_deleted(self, user_id: int) -> bool:
        """
        Whether the user's profile has been soft-deleted.

        `UserProfile.objects` (SoftDeleteManager) already excludes
        is_deleted=True rows, so it can't tell "no profile" apart from
        "deleted profile" — go through `all_with_deleted()` explicitly.
        """
        return (
            UserProfile.objects.all_with_deleted().filter(user_id=user_id, is_deleted=True).exists()
        )


class PasswordResetTokenRepo(PasswordResetTokenRepositoryPort):
    """
    Django ORM implementation of PasswordResetTokenRepositoryPort.

    Handles password reset token storage and validation.
    """

    def _to_entity(self, token_model: PasswordResetToken) -> PasswordResetTokenEntity:
        """
        Convert Django PasswordResetToken model to entity.

        Args:
            token_model: Django PasswordResetToken instance

        Returns:
            PasswordResetTokenEntity
        """
        entity = PasswordResetTokenEntity()
        entity.id = token_model.id
        entity.user_id = token_model.user_id
        entity.token = token_model.token
        entity.created_at = token_model.created_at
        return entity

    def create_token(self, user_id: int, token: str) -> PasswordResetTokenEntity:
        """
        Create a password reset token.

        Args:
            user_id: User's ID
            token: Reset token string

        Returns:
            PasswordResetTokenEntity
        """
        token_model = PasswordResetToken.objects.create(user_id=user_id, token=token)
        return self._to_entity(token_model)

    def get_token(self, user_id: int, token: str) -> PasswordResetTokenEntity | None:
        """
        Retrieve a password reset token.

        Args:
            user_id: User's ID
            token: Reset token string

        Returns:
            PasswordResetTokenEntity if found, None otherwise
        """
        try:
            token_model = PasswordResetToken.objects.get(user_id=user_id, token=token)
            return self._to_entity(token_model)
        except PasswordResetToken.DoesNotExist:
            return None

    def is_expired(self, token_entity: PasswordResetTokenEntity) -> bool:
        """
        Check if token is expired.

        Window comes from settings.PASSWORD_RESET_EXPIRY_MINUTES (default 15).

        Args:
            token_entity: Token to check

        Returns:
            True if expired, False otherwise
        """
        created_at = (
            PasswordResetToken.objects.filter(id=token_entity.id)
            .values_list("created_at", flat=True)
            .first()
        )
        if created_at is None:
            # A token row that no longer exists is spent, not merely unexpired.
            return True

        expiry_minutes = int(settings.PASSWORD_RESET_EXPIRY_MINUTES)
        return timezone.now() > created_at + timedelta(minutes=expiry_minutes)

    def delete_token(self, user_id: int, token: str) -> None:
        """
        Delete a password reset token.

        Args:
            user_id: User's ID
            token: Reset token string
        """
        PasswordResetToken.objects.filter(user_id=user_id, token=token).delete()

    def delete_all_tokens_for_user(self, user_id: int) -> None:
        """
        Delete every outstanding password reset token for a user.

        Args:
            user_id: User's ID
        """
        PasswordResetToken.objects.filter(user_id=user_id).delete()

    def generate_reset_token(self, user_id: int) -> str:
        """
        Generate a secure reset token for user.

        Uses Django's built-in token generator for security.

        Args:
            user_id: User's ID

        Returns:
            Token string
        """
        try:
            user = User.objects.get(id=user_id)
            return account_activation_token.make_token(user)
        except User.DoesNotExist:
            raise UserNotFoundException(f"User with ID {user_id} not found")

    def verify_activation_token(self, user_id: int, token: str) -> bool:
        """
        Check an activation token against the user it claims to be for.

        Returns False rather than raising for a missing user: an activation
        URL carrying an unknown uid is an invalid link, not an error the
        caller should have to distinguish.

        Note this is inherently single-use. TokenGenerator._make_hash_value
        includes user.is_active, so activating the account changes the hash
        and the same link stops validating.
        """
        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            return False
        return account_activation_token.check_token(user, token)

    def encode_uid(self, user_id: int) -> str:
        """Encode a user ID for a reset/activation URL."""
        return urlsafe_base64_encode(force_bytes(user_id))

    def decode_uid(self, uidb64: str) -> int:
        """
        Decode a URL-encoded user ID.

        Raises:
            InvalidResetLinkException: If the value is not decodable to an int.
                Raised here rather than translated by the caller so a malformed
                uid reaches the client as a 400, not an unhandled 500.
        """
        try:
            return int(urlsafe_base64_decode(uidb64).decode())
        except (TypeError, ValueError, OverflowError) as exc:
            raise InvalidResetLinkException() from exc


class TokenServiceRepo(TokenServicePort):
    """
    Django ORM implementation of TokenServicePort.

    Handles JWT token refresh operations.
    """

    def validate_refresh_token(self, token_str: str) -> bool:
        """
        Validate a refresh token.

        Args:
            token_str: Refresh token string

        Returns:
            True if valid, False otherwise
        """
        try:
            RefreshToken(token_str)
            return True
        except TokenError:
            return False

    def create_access_token_from_refresh(self, refresh_token: str) -> str:
        """
        Create new access token from refresh token.

        Args:
            refresh_token: Valid refresh token string

        Returns:
            New access token string

        Raises:
            TokenError: If refresh token is invalid
        """
        try:
            token = RefreshToken(refresh_token)
            return str(token.access_token)
        except TokenError as e:
            raise e
