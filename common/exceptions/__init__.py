"""
Common Exceptions Module

Provides generic exception classes that can be used across the entire system.
Each exception has a consistent HTTP status code and a default message that can be overridden.

NOTE: `custom_exception_handler` is deliberately NOT re-exported here. Importing
it pulls in `rest_framework.views`, which resolves DRF settings, which imports
the auth classes, which import this package — a circular import while this
module is still initializing. Reference it by its full path instead, as
settings.py does:
    "common.exceptions.exception_handler.custom_exception_handler"
"""

from .exceptions import (
    AccountInactiveException,
    AlreadyExistsException,
    # 400 - Client Errors
    BadRequestException,
    # Base
    BaseApplicationException,
    # 409 - Conflict
    ConflictException,
    DatabaseException,
    DuplicateEntryException,
    ExpiredTokenException,
    # 403 - Authorization
    ForbiddenException,
    # 500 - Server Errors
    InternalServerException,
    InvalidCredentialsException,
    InvalidEmailException,
    InvalidInputException,
    InvalidTokenException,
    MissingFieldException,
    NotFoundException,  # Alias
    NotImplementedException,
    # 404 - Not Found
    ObjectNotFoundException,
    OperationNotAllowedException,
    PasswordMismatchException,
    # 413 - Payload Too Large
    PayloadTooLargeException,
    # 503 - Service Unavailable
    ServiceUnavailableException,
    # 401 - Authentication
    UnauthorizedException,
    ValidationException,
    WeakPasswordException,
)

__all__ = [
    # Base
    "BaseApplicationException",
    # 400 - Client Errors
    "BadRequestException",
    "ValidationException",
    "InvalidInputException",
    "MissingFieldException",
    "PasswordMismatchException",
    "WeakPasswordException",
    "InvalidEmailException",
    # 401 - Authentication
    "UnauthorizedException",
    "InvalidCredentialsException",
    "InvalidTokenException",
    "ExpiredTokenException",
    # 403 - Authorization
    "ForbiddenException",
    "AccountInactiveException",
    "OperationNotAllowedException",
    # 404 - Not Found
    "ObjectNotFoundException",
    "NotFoundException",
    # 409 - Conflict
    "ConflictException",
    "AlreadyExistsException",
    "DuplicateEntryException",
    # 413 - Payload Too Large
    "PayloadTooLargeException",
    # 500 - Server Errors
    "InternalServerException",
    "DatabaseException",
    "NotImplementedException",
    # 503 - Service Unavailable
    "ServiceUnavailableException",
]
