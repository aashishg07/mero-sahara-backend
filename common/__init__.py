"""
Common Module

This module provides shared utilities, exceptions, and managers used throughout the application.

Submodules:
    - exceptions: Generic exception classes
    - managers: Custom Django managers
    - utils: Utility functions and models
"""

# Import from submodules for backward compatibility
from .exceptions import *
from .managers import *
from .utils import *

# Explicitly define what should be available when using "from common import *"
__all__ = [
    # Exceptions
    "BaseApplicationException",
    "BadRequestException",
    "ValidationException",
    "InvalidInputException",
    "MissingFieldException",
    "PasswordMismatchException",
    "WeakPasswordException",
    "InvalidEmailException",
    "UnauthorizedException",
    "InvalidCredentialsException",
    "InvalidTokenException",
    "ExpiredTokenException",
    "ForbiddenException",
    "AccountInactiveException",
    "OperationNotAllowedException",
    "ObjectNotFoundException",
    "NotFoundException",
    "ConflictException",
    "AlreadyExistsException",
    "DuplicateEntryException",
    "InternalServerException",
    "DatabaseException",
    "NotImplementedException",
    "ServiceUnavailableException",
    # NOTE: custom_exception_handler is intentionally absent — see
    # common/exceptions/__init__.py for why (circular import via DRF settings).
    # Managers
    "SoftDeleteManager",
    "SoftDeleteQuerySet",
    # Utils
    "DateTimeStamp",
    "Paginator",
    "CustomPagination",
    "DEFAULT_PAGE_SIZE",
    "MAX_PAGE_SIZE",
    "MIN_PAGE_SIZE",
    # calculate_total_pages / validate_page_size / get_page_number_from_request
    # / paginate_queryset are Paginator static methods, not module-level names —
    # listing them here made `from common import *` raise AttributeError.
    "get_email_branding_context",
    # Response Helpers
    "APIResponse",
]
