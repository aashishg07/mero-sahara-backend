"""
Authentication Domain Entities - Pure Python

Represents authentication-related domain concepts.
No framework dependencies.
"""

from dataclasses import dataclass
from datetime import datetime

from user.domain.error.errors import (
    PasswordRequiredException,
    PasswordsDoNotMatchException,
    SamePasswordException,
    UsernameEmailRequiredException,
    WeakPasswordException,
)


@dataclass(frozen=True)
class LoginCredentials:
    """
    Value object representing login credentials.

    Attributes:
        identifier: Username or email
        password: Plain text password (will be verified, not stored)
    """

    identifier: str
    password: str

    def __post_init__(self):
        if not self.identifier or not self.identifier.strip():
            raise UsernameEmailRequiredException()
        if not self.password:
            raise PasswordRequiredException()


@dataclass(frozen=True)
class AuthTokens:
    """
    Value object representing JWT token pair.

    Attributes:
        access_token: JWT access token
        refresh_token: JWT refresh token
        token_type: Type of token (default: "Bearer")
    """

    access_token: str
    refresh_token: str
    token_type: str = "Bearer"


@dataclass(frozen=True)
class AuthenticatedUser:
    """
    Represents an authenticated user session.

    Attributes:
        user_id: User's unique identifier
        username: User's username
        email: User's email
        is_active: Whether account is active
        last_login: Last login timestamp
    """

    user_id: int
    username: str
    email: str
    is_active: bool
    last_login: datetime | None = None


@dataclass(frozen=True)
class PasswordResetRequest:
    """
    Value object for password reset request.

    Attributes:
        user_id: User requesting reset
        token: Reset token
        uid: Base64 encoded user ID
        email: User's email for notification
        username: User's username for personalization
    """

    user_id: int
    token: str
    uid: str
    email: str
    username: str


@dataclass(frozen=True)
class PasswordResetData:
    """
    Value object for password reset submission.

    Attributes:
        uid: Base64 encoded user ID from reset link
        token: Reset token from reset link
        new_password: New password to set
        confirm_password: Password confirmation

    Raises:
        PasswordsDoNotMatchException: When passwords don't match
        WeakPasswordException: When password doesn't meet requirements
    """

    uid: str
    token: str
    new_password: str
    confirm_password: str

    def __post_init__(self):
        if self.new_password != self.confirm_password:
            raise PasswordsDoNotMatchException()
        if not self.new_password or len(self.new_password) < 8:
            raise WeakPasswordException()


@dataclass(frozen=True)
class PasswordChangeData:
    """
    Value object for password change (authenticated user).

    Attributes:
        user_id: User changing password
        old_password: Current password for verification
        new_password: New password to set
        confirm_password: Password confirmation

    Raises:
        PasswordsDoNotMatchException: When passwords don't match
        WeakPasswordException: When password doesn't meet requirements
    """

    user_id: int
    old_password: str
    new_password: str
    confirm_password: str

    def __post_init__(self):
        if self.new_password != self.confirm_password:
            raise PasswordsDoNotMatchException()
        if self.new_password == self.old_password:
            raise SamePasswordException()
        if not self.new_password or len(self.new_password) < 8:
            raise WeakPasswordException()


class PasswordResetTokenEntity:
    """
    Entity representing a password reset token.

    Used for token persistence and expiry checking.
    Not frozen to allow repository to set fields after creation.

    Attributes:
        id: Token record ID in database
        user_id: User requesting password reset
        token: Reset token string
        created_at: Token creation timestamp
    """

    id: int
    user_id: int
    token: str
    created_at: datetime
