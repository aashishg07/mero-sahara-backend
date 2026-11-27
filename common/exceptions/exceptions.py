"""
Common Exception Classes

This module provides generic exception classes that can be used across the entire system.
Each exception has a consistent HTTP status code and a default message that can be overridden.

Usage:
    # Use default message
    raise ObjectNotFoundException()

    # Override message
    raise ObjectNotFoundException("User with ID 123 not found")

Benefits:
    - Consistent status codes across the system
    - Reduces code duplication
    - Makes it easy to understand the type of error
    - Domain-specific exceptions can inherit from these
"""

from typing import Any


class BaseApplicationException(Exception):
    """
    Base exception for all application errors.

    All custom exceptions should inherit from this class.
    Status Code: 500 (Internal Server Error)
    """

    status_code = 500
    message = "An error occurred"

    def __init__(self, message: str | None = None):
        """
        Initialize exception with optional custom message.

        Args:
            message: Optional custom error message
        """
        if message:
            self.message = message
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        """
        Convert exception to dictionary for JSON response.

        Returns:
            Dictionary with message and status code
        """
        return {
            "message": self.message,
            "code": self.status_code,
        }


# ============================================
# Client Error Exceptions (4xx)
# ============================================


class BadRequestException(BaseApplicationException):
    """
    Raised when the request is malformed or invalid.
    Status Code: 400 (Bad Request)
    """

    status_code = 400
    message = "Bad request"


class ValidationException(BaseApplicationException):
    """
    Raised when data validation fails.
    Status Code: 400 (Bad Request)
    """

    status_code = 400
    message = "Validation failed"


class UnauthorizedException(BaseApplicationException):
    """
    Raised when authentication is required but not provided or invalid.
    Status Code: 401 (Unauthorized)
    """

    status_code = 401
    message = "Authentication required"


class ForbiddenException(BaseApplicationException):
    """
    Raised when user doesn't have permission to access resource.
    Status Code: 403 (Forbidden)
    """

    status_code = 403
    message = "Permission denied"


class ObjectNotFoundException(BaseApplicationException):
    """
    Raised when a requested object/resource is not found.
    Status Code: 404 (Not Found)

    Examples:
        raise ObjectNotFoundException("User not found")
        raise ObjectNotFoundException("Profile with ID 123 not found")
        raise ObjectNotFoundException("Token not found")
    """

    status_code = 404
    message = "Object not found"


# Alias for backward compatibility
NotFoundException = ObjectNotFoundException


class ConflictException(BaseApplicationException):
    """
    Raised when there's a conflict with existing data.
    Status Code: 409 (Conflict)
    """

    status_code = 409
    message = "Resource conflict"


class AlreadyExistsException(ConflictException):
    """
    Raised when attempting to create a resource that already exists.
    Status Code: 409 (Conflict)

    Examples:
        raise AlreadyExistsException("User with this email already exists")
        raise AlreadyExistsException("Username already taken")
    """

    message = "Resource already exists"


class InvalidInputException(ValidationException):
    """
    Raised when input data is invalid.
    Status Code: 400 (Bad Request)
    """

    message = "Invalid input provided"


class MissingFieldException(ValidationException):
    """
    Raised when a required field is missing.
    Status Code: 400 (Bad Request)
    """

    message = "Required field is missing"


class InvalidTokenException(UnauthorizedException):
    """
    Raised when a token (JWT, reset, activation, etc.) is invalid.
    Status Code: 401 (Unauthorized)
    """

    message = "Invalid token"


class ExpiredTokenException(UnauthorizedException):
    """
    Raised when a token has expired.
    Status Code: 401 (Unauthorized)
    """

    message = "Token has expired"


class InvalidCredentialsException(UnauthorizedException):
    """
    Raised when login credentials are invalid.
    Status Code: 401 (Unauthorized)
    Note: Use generic message to prevent user enumeration
    """

    message = "Invalid credentials"


class AccountInactiveException(ForbiddenException):
    """
    Raised when account is inactive or disabled.
    Status Code: 403 (Forbidden)
    """

    message = "Account is inactive"


# ============================================
# Server Error Exceptions (5xx)
# ============================================


class InternalServerException(BaseApplicationException):
    """
    Raised when an internal server error occurs.
    Status Code: 500 (Internal Server Error)
    """

    status_code = 500
    message = "Internal server error"


class PayloadTooLargeException(BaseApplicationException):
    """
    Raised when an upload exceeds the configured size limit.
    Status Code: 413 (Content Too Large)

    Separate from ValidationException on purpose. A client needs to tell "this
    body is too big" apart from "this field is wrong" without string-matching a
    message: the first is retryable with a smaller file, the second is not.
    The size limits themselves are DOCUMENT_MAX_FILE_SIZE and
    MAX_IMAGE_UPLOAD_SIZE in config/settings.py.
    """

    status_code = 413
    message = "Upload exceeds the maximum allowed size"


class ServiceUnavailableException(BaseApplicationException):
    """
    Raised when a service is temporarily unavailable.
    Status Code: 503 (Service Unavailable)
    """

    status_code = 503
    message = "Service temporarily unavailable"


class DatabaseException(InternalServerException):
    """
    Raised when a database operation fails.
    Status Code: 500 (Internal Server Error)
    """

    message = "Database operation failed"


# ============================================
# Specific Use Case Exceptions
# ============================================


class PasswordMismatchException(ValidationException):
    """
    Raised when passwords don't match.
    Status Code: 400 (Bad Request)
    """

    message = "Passwords do not match"


class WeakPasswordException(ValidationException):
    """
    Raised when password doesn't meet strength requirements.
    Status Code: 400 (Bad Request)
    """

    message = "Password does not meet strength requirements"


class InvalidEmailException(ValidationException):
    """
    Raised when email format is invalid.
    Status Code: 400 (Bad Request)
    """

    message = "Invalid email format"


class DuplicateEntryException(ConflictException):
    """
    Raised when attempting to create a duplicate entry.
    Status Code: 409 (Conflict)
    """

    message = "Duplicate entry"


class NotImplementedException(InternalServerException):
    """
    Raised when a feature is not yet implemented.
    Status Code: 500 (Internal Server Error)
    """

    message = "Feature not implemented"


class OperationNotAllowedException(ForbiddenException):
    """
    Raised when an operation is not allowed in the current state.
    Status Code: 403 (Forbidden)
    """

    message = "Operation not allowed"
