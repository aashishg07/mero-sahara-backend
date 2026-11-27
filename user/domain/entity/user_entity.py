import re
from dataclasses import dataclass
from typing import Any

from user.domain.error.errors import (
    InvalidEmailException,
    InvalidPasswordException,
    InvalidUsernameException,
)


@dataclass(frozen=True)
class UserEntity:
    """
    Core User Domain Entity - Immutable, Pure Python

    Represents the essential user data and enforces business rules.
    Can be used in any context (Django, FastAPI, CLI, Celery, tests).

    Attributes:
        username: Unique username (min 3 chars, required)
        email: Unique email address (required)
        first_name: User's first name (required)
        last_name: User's last name (required)
        password: Hashed password (optional for retrieval)
        id: Database ID (populated after creation)
        is_active: Account active status
        is_superuser: Superuser status — needed by the login paths
            (AuthUserUseCase.login / CustomTokenObtainPairSerializer) to
            apply the superuser IP restriction (see
            common/utils/client_ip.py). Defaults False so every existing
            construction site that doesn't pass it is unaffected.

    Raises:
        InvalidUsernameException: If username, first_name, or last_name is invalid
        InvalidEmailException: If email format is invalid
        InvalidPasswordException: If password doesn't meet requirements
    """

    username: str
    email: str
    first_name: str
    last_name: str
    password: str | None = None  # Optional for retrieval scenarios
    id: int | None = None
    is_active: bool = True
    is_superuser: bool = False

    def __post_init__(self):
        """
        Validate entity on creation (runs automatically).
        Domain rules are enforced here.
        """
        # Import here to avoid circular imports
        from user.domain.error.errors import InvalidEmailException, InvalidUsernameException

        if not isinstance(self.username, str):
            raise InvalidUsernameException("Username must be a string")

        if not isinstance(self.email, str):
            raise InvalidEmailException("Email must be a string")

        if not isinstance(self.first_name, str):
            raise InvalidUsernameException("First name must be a string")

        if not isinstance(self.last_name, str):
            raise InvalidUsernameException("Last name must be a string")

        # Business rule validation
        self._validate_username()
        self._validate_email()
        self._validate_names()

        # Only validate password if provided (creation flow)
        if self.password is not None:
            self._validate_password()

    def _validate_username(self):
        """
        Business Rule: Username must be valid
        - Cannot be empty
        - Must be at least 3 characters
        """
        if not self.username.strip():
            raise InvalidUsernameException("Username required")
        if len(self.username) < 3:
            raise InvalidUsernameException("Username must be at least 3 characters")

    def _validate_email(self):
        """
        Business Rule: Email must be valid format
        - Must contain @ symbol (basic check)
        """
        if "@" not in self.email:
            raise InvalidEmailException()  # Use default message

    def _validate_names(self):
        """
        Business Rule: First name and last name must be valid
        - If provided (not empty), cannot be only whitespace
        - For backward compatibility, empty strings are allowed (existing users)
        - New registrations enforce required names via serializer validation
        """
        # Only validate if first_name is provided
        if self.first_name and not self.first_name.strip():
            raise InvalidUsernameException("First name cannot be only whitespace")
        # Only validate if last_name is provided
        if self.last_name and not self.last_name.strip():
            raise InvalidUsernameException("Last name cannot be only whitespace")

    def _validate_password(self):
        UserEntity.validate_password_strength(self.password)

    @staticmethod
    def validate_password_strength(password: str):
        """
        Business Rule: Password complexity requirements
        - Minimum 8 characters
        - At least one uppercase letter
        - At least one lowercase letter
        - At least one digit
        - At least one special character

        Can be called independently for password change validation.
        """

        if not isinstance(password, str):
            raise InvalidPasswordException("Password must be a string")

        if len(password) < 8:
            raise InvalidPasswordException("Password must be at least 8 characters")

        if not re.search(r"[A-Z]", password):
            raise InvalidPasswordException("Password must contain at least one uppercase letter")

        if not re.search(r"[a-z]", password):
            raise InvalidPasswordException("Password must contain at least one lowercase letter")

        if not re.search(r"[0-9]", password):
            raise InvalidPasswordException("Password must contain at least one digit")

        if not re.search(r"[!@#$%^&*(),.?\":{}|<>]", password):
            raise InvalidPasswordException("Password must contain at least one special character")


@dataclass
class UserProfileEntity:
    """
    Extended User Profile Entity

    Represents additional user information beyond core authentication data.
    Mutable (not frozen) to allow field updates.

    Note: Images are stored as paths/URLs (strings), not file objects.
    File handling is done in the adapter/infrastructure layer.
    """

    user: int
    username: str
    email: str
    id: int | None = None
    first_name: str | None = None
    last_name: str | None = None
    first_name_ne: str | None = None
    last_name_ne: str | None = None
    middle_name: str | None = None
    middle_name_ne: str | None = None
    gender: str | None = None
    phone: str | None = None
    office_number: str | None = None
    address: str | None = None
    image: str | None = None  # File path/URL as string
    thumbnail: str | None = None  # File path/URL as string
    is_superuser: bool = False


@dataclass
class UpdateUserProfileEntity:
    """
    Entity specifically for updating user profile data.
    Only contains fields that are allowed to be updated.
    """

    first_name: str | None = None
    last_name: str | None = None
    first_name_ne: str | None = None
    last_name_ne: str | None = None
    middle_name: str | None = None
    middle_name_ne: str | None = None
    gender: str | None = None
    phone: str | None = None
    office_number: str | None = None
    address: str | None = None
    image: Any | None = None
