"""
Authentication Use Cases - Pure Business Logic

Handles login, password reset, password change, and account activation.
NO framework dependencies allowed here!
"""

import logging

from user.domain.entity.auth_user_entity import (
    LoginCredentials,
    PasswordChangeData,
    PasswordResetData,
)
from user.domain.entity.user_entity import UserEntity
from user.domain.error.errors import (
    ExpiredResetLinkException,
    # Activation exceptions
    InvalidPasswordCredentialsException,
    InvalidRefreshTokenException,
    # Token exceptions
    InvalidResetLinkException,
    OldPasswordIncorrectException,
    UserInactiveException,
    # Login exceptions
    UserNotFoundByIdentifierException,
    # User exceptions
    WeakPasswordException,
)
from user.domain.ports.auth_user_port import (
    AuthRepositoryPort,
    PasswordResetTokenRepositoryPort,
    TokenServicePort,
)
from user.domain.ports.notification_port import NotificationServicePort

logger = logging.getLogger(__name__)


class AuthUserUseCase:
    """
    Authentication business logic.

    Handles user authentication, password management, and account activation.
    Depends on ports (interfaces), not concrete implementations.
    """

    def __init__(
        self,
        auth_repository: AuthRepositoryPort,
        token_repository: PasswordResetTokenRepositoryPort,
        notification_service: NotificationServicePort,
        base_reset_url: str,
        send_emails: bool = True,
    ):
        """
        Initialize with dependencies injected.

        Args:
            auth_repository: Implementation of AuthRepositoryPort
            token_repository: Implementation of PasswordResetTokenRepositoryPort
            notification_service: Implementation of NotificationServicePort
            base_reset_url: Base URL for password reset links
            send_emails: Whether to send notification emails (for testing)
        """
        self.auth_repo = auth_repository
        self.token_repo = token_repository
        self.notification_service = notification_service
        self.base_reset_url = base_reset_url
        self.send_emails = send_emails

    def login(
        self, credentials: LoginCredentials, use_cookie: bool = False
    ) -> tuple[dict[str, str], str, str, UserEntity]:
        """
        Authenticate user and generate tokens.

        Business Rules:
        - Identifier must exist
        - Password must match
        - User must be active
        - Last login timestamp is updated

        Args:
            credentials: LoginCredentials with identifier and password
            use_cookie: Whether to format response for cookie authentication

        Returns:
            Tuple of (response_data, access_token, refresh_token, user).

            The authenticated user is returned because every caller needs it
            afterwards — for the superuser IP allowlist check and the login
            audit entry. They each used to re-query it by identifier, one of
            them by reaching through this usecase into its own repository.

        Raises:
            InvalidCredentialsException: Invalid username/email or password
            UserInactiveException: User account is not active
        """
        # Normalize identifier
        identifier = credentials.identifier.strip().lower()

        # Find user by username or email
        user = self.auth_repo.find_by_identifier(identifier)
        if not user:
            raise UserNotFoundByIdentifierException()

        # Check if user is active
        if not user.is_active:
            raise UserInactiveException()

        # Verify password
        if not self.auth_repo.verify_password(user.id, credentials.password):
            raise InvalidPasswordCredentialsException()

        # Update last login timestamp
        self.auth_repo.update_last_login(user.id)

        # Generate JWT tokens
        tokens = self.auth_repo.generate_tokens(user.id)

        if use_cookie:
            # Return minimal response for cookie-based auth
            response_data = {"detail": "Logged in successfully"}
            return response_data, tokens.access_token, tokens.refresh_token, user

        # Return tokens in response body
        return (
            {"access": tokens.access_token, "refresh": tokens.refresh_token},
            tokens.access_token,
            tokens.refresh_token,
            user,
        )

    def request_password_reset(self, email: str) -> None:
        """
        Initiate password reset flow.

        Business Rules:
        - Always returns success (prevents email enumeration)
        - If user exists, generates token and sends email
        - Token expires after 15 minutes

        Args:
            email: User's email address

        Note:
            Does not raise exceptions for security reasons
        """
        # Find user by email
        user = self.auth_repo.find_by_identifier(email.lower())
        if not user:
            # Silent fail for security (prevent email enumeration)
            return

        # Generate reset token
        token = self.token_repo.generate_reset_token(user.id)

        # Store token in database
        self.token_repo.create_token(user.id, token)

        # Build reset link. UID encoding is delegated to the port so this
        # module stays free of framework imports.
        uid = self.token_repo.encode_uid(user.id)
        reset_link = f"{self.base_reset_url}/{uid}/{token}/"

        # Send email notification
        if self.send_emails:
            self.notification_service.send_password_reset_email(
                email=user.email, username=user.username, reset_link=reset_link
            )
        else:
            # Email sending disabled. Surface the link at DEBUG level only —
            # the link embeds a live reset token, so it must never reach
            # stdout or a production log. See rules/security.md ("never log tokens").
            logger.debug("Password reset link generated for user_id=%s", user.id)

    def reset_password(self, reset_data: PasswordResetData) -> None:
        """
        Reset password using token from email.

        Business Rules:
        - Token must be valid and not expired
        - Passwords must match
        - Password must meet strength requirements
        - Token is deleted after successful reset

        Args:
            reset_data: PasswordResetData with uid, token, and passwords

        Raises:
            UserNotFoundException: User ID not found
            InvalidTokenException: Token is invalid
            TokenExpiredException: Token has expired
            InvalidPasswordException: Password doesn't meet requirements
        """
        # decode_uid raises InvalidResetLinkException on a malformed uid.
        user_id = self.token_repo.decode_uid(reset_data.uid)

        # Get user
        user = self.auth_repo.get_user_by_id(user_id)
        if not user:
            raise InvalidResetLinkException()

        # A soft-deleted account must not be able to complete a reset —
        # otherwise an invite-completion reset (below) would silently
        # reactivate an account that was deleted after the invite email went
        # out. Checked via profile deletion state specifically, not
        # `is_active` — an invited-but-not-yet-completed account is also
        # is_active=False, and that reset must still be allowed to proceed.
        if self.auth_repo.is_profile_deleted(user_id):
            raise InvalidResetLinkException()

        # Validate token exists
        token_entity = self.token_repo.get_token(user_id, reset_data.token)
        if not token_entity:
            raise InvalidResetLinkException()

        # Check if token expired
        if self.token_repo.is_expired(token_entity):
            raise ExpiredResetLinkException()

        # Validate password strength (using entity validation).
        #
        # Let it propagate. validate_password_strength raises
        # InvalidPasswordException — already a ValidationException, so already a
        # 400 — carrying the specific reason ("must contain at least one
        # uppercase letter"). This used to be wrapped in
        # `except Exception: raise WeakPasswordException()`, which replaced that
        # with the generic catch-all message and left the caller guessing which
        # rule they broke.
        from user.domain.entity.user_entity import UserEntity

        UserEntity.validate_password_strength(reset_data.new_password)

        # An account with no usable password has never been set up — it can
        # only have come from the admin invite flow. Completing this form is
        # that user's activation step, so flip them active.
        #
        # Checked BEFORE set_password, since setting one makes it usable.
        # Scoped this narrowly on purpose: activating on *every* reset would
        # let an administratively deactivated user re-enable themselves just
        # by running "forgot password", which is the same un-ban hole the
        # activation-token fix closed.
        is_invite_completion = not self.auth_repo.has_usable_password(user_id)

        # Set new password
        self.auth_repo.set_password(user_id, reset_data.new_password)

        if is_invite_completion:
            self.auth_repo.activate_user(user_id)

        # Delete used token
        self.token_repo.delete_token(user_id, reset_data.token)

    def change_password(self, change_data: PasswordChangeData) -> None:
        """
        Change password for authenticated user.

        Business Rules:
        - User must be authenticated
        - Old password must be correct
        - New passwords must match
        - New password must meet strength requirements

        Args:
            change_data: PasswordChangeData with old and new passwords

        Raises:
            InvalidCredentialsException: Old password is incorrect
            InvalidPasswordException: New password doesn't meet requirements
        """
        # Verify old password
        if not self.auth_repo.verify_password(change_data.user_id, change_data.old_password):
            raise OldPasswordIncorrectException()

        # Validate new password strength
        from user.domain.entity.user_entity import UserEntity

        try:
            UserEntity.validate_password_strength(change_data.new_password)
        except Exception:
            raise WeakPasswordException()

        # Set new password
        self.auth_repo.set_password(change_data.user_id, change_data.new_password)

    def activate_user(self, uid: str, token: str) -> bool:
        """
        Activate user account via email verification.

        Business Rules:
        - Link must be valid
        - User must exist
        - Token must actually be signed for that user
        - Account is activated on success

        The token check is not optional. Without it, decoding the uid is the
        only barrier, and uids are sequential integers in base64 — anyone
        could iterate them and silently re-activate accounts an admin had
        deliberately deactivated, defeating the UserInactiveException login
        gate. Single-use falls out of the token generator: it hashes
        user.is_active, so activating invalidates the link.

        Args:
            uid: Base64 encoded user ID
            token: Activation token

        Returns:
            True if activated successfully, False otherwise
        """
        try:
            # Decode user ID via the port (no framework import here)
            user_id = self.token_repo.decode_uid(uid)

            # Verify user exists
            user = self.auth_repo.get_user_by_id(user_id)
            if not user:
                return False

            # Verify the token was actually issued for this user
            if not self.token_repo.verify_activation_token(user_id, token):
                return False

            # Activate user
            self.auth_repo.activate_user(user_id)
            return True

        except (InvalidResetLinkException, TypeError, ValueError, OverflowError):
            # Contract is True/False, never raise: a malformed uid is an invalid
            # link, not a 400. decode_uid raises InvalidResetLinkException now.
            return False

    def get_user_by_id(self, user_id: int) -> UserEntity | None:
        """
        Get user by ID.

        Args:
            user_id: User's ID

        Returns:
            UserEntity if found, None otherwise
        """
        return self.auth_repo.get_user_by_id(user_id)


class TokenUseCase:
    """
    JWT token refresh operations.
    """

    def __init__(self, token_service: TokenServicePort):
        """
        Initialize with token service.

        Args:
            token_service: Implementation of TokenServicePort
        """
        self.token_service = token_service

    def refresh_access_token(self, refresh_token: str) -> str:
        """
        Generate new access token from refresh token.

        Args:
            refresh_token: Valid refresh token string

        Returns:
            New access token string

        Raises:
            InvalidTokenException: Token is invalid or expired
        """
        if not refresh_token:
            raise InvalidRefreshTokenException()

        # Validate refresh token
        if not self.token_service.validate_refresh_token(refresh_token):
            raise InvalidRefreshTokenException()

        # Generate new access token
        new_access_token = self.token_service.create_access_token_from_refresh(refresh_token)
        return new_access_token
