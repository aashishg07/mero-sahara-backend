"""
User domain-specific exceptions
These inherit from base exceptions but add domain context
"""

from common.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
    UnauthorizedException,
    ValidationException,
)


class UserNotFoundException(NotFoundException):
    """Raised when user is not found"""

    message = "User not found"


class UserAlreadyExistsException(ConflictException):
    """Raised when username already exists"""

    message = "Username already exists"


class InvalidCredentialsException(UnauthorizedException):
    """Raised when login credentials are invalid (generic for API responses)"""

    message = "Invalid email or password"


# ============================================
# Specific Authentication Exceptions
# ============================================


class UserNotFoundByIdentifierException(UnauthorizedException):
    """Raised when user is not found by username/email during login"""

    message = "User with this username or email does not exist"


class InvalidPasswordCredentialsException(UnauthorizedException):
    """Raised when password is incorrect during login"""

    message = "Incorrect password provided"


class EmailNotVerifiedException(UnauthorizedException):
    """Raised when user email is not verified"""

    message = "Email verification required"


class InvalidPasswordException(ValidationException):
    """Raised when password doesn't meet requirements (deprecated, use specific ones below)"""

    message = "Invalid password"


class WeakPasswordException(ValidationException):
    """Raised when password doesn't meet strength requirements"""

    message = "Password does not meet strength requirements: minimum 8 characters, at least one uppercase, one lowercase, one digit, and one special character"


class SamePasswordException(ValidationException):
    """Raised when the new password matches the current one during password change"""

    message = "New password must be different from your current password"


class OldPasswordIncorrectException(BadRequestException):
    """Raised when old password is incorrect during password change"""

    message = "Current password is incorrect"


class UserInactiveException(ForbiddenException):
    """Raised when user account is inactive"""

    message = "User account is inactive. Please contact support or verify your email."


class InvalidActivationLinkException(ValidationException):
    """Raised when email activation link is invalid"""

    message = "Email activation link is invalid or has already been used"


class EmailAlreadyExistsError(ConflictException):
    """Raised when email already exists"""

    message = "Email already exists"


class InvalidEmailException(ValidationException):
    """Raised when email format is invalid"""

    message = "Invalid email format"


class InvalidUsernameException(ValidationException):
    """Raised when username is invalid"""

    message = "Invalid username, username must be string."


class InvalidGenderException(ValidationException):
    """Raised when gender value is invalid"""

    message = "Invalid gender value"


class UsernameEmailRequiredException(ValidationException):
    """Raised when a required field is missing"""

    message = "Username or Email field is missing"


class PasswordRequiredException(ValidationException):
    """Raised when password field is missing"""

    message = "Password field is missing"


class UnknownErrorException(ValidationException):
    """Raised when an unknown error occurs"""

    message = "An unknown error occurred"
    status_code = 500


class MissingRequiredFieldException(ValidationException):
    """Raised when a required field is missing"""

    message = "A required field is missing"


class PasswordMismatchException(ValidationException):
    """Raised when passwords do not match"""

    message = "Passwords do not match"


class PasswordsDoNotMatchException(ValidationException):
    """Raised when new password and confirm password don't match"""

    message = "New password and confirmation password do not match"


class InvalidTokenException(ValidationException):
    """Raised when a token is invalid (generic)"""

    message = "Invalid token"


class InvalidResetLinkException(ValidationException):
    """Raised when password reset link is invalid"""

    message = "Password reset link is invalid. Please request a new password reset."


class ExpiredResetLinkException(ValidationException):
    """Raised when password reset link has expired"""

    message = "Password reset link has expired. Please request a new password reset."


class TokenExpiredException(ValidationException):
    """Raised when a token has expired (generic)"""

    message = "Token has expired"


class InvalidRefreshTokenException(UnauthorizedException):
    """Raised when JWT refresh token is invalid or expired"""

    message = "Invalid or expired refresh token"


class NotAuthenticated(UnauthorizedException):
    message = "User is not authenticated."


class UserProfileNotFoundException(NotFoundException):
    message = "User profile not found"


class UserProfileAlreadyExistsException(ConflictException):
    message = "User profile already exists"


class EmailSentMessage:
    """Message indicating that an email has been sent"""

    default_message = "If this email is registered, you will receive an email shortly."
