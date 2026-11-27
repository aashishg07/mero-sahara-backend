# Exception Handling Guide

This guide explains how to use the centralized exception system in this project.

## Overview

The project uses a two-tier exception system:

1. **Generic Exceptions** (`common/exceptions.py`) - Reusable across the entire system
2. **Domain-Specific Exceptions** (`user/domain/error/errors.py`) - Inherit from generic exceptions

## Benefits

✅ **Consistent Status Codes** - Same error type always returns same status code
✅ **Reduced Duplication** - Reuse exceptions across different modules  
✅ **Clear Intent** - Exception name clearly indicates the error type
✅ **Easy to Maintain** - Central location for all base exceptions

---

## Never raise a bare `ValueError` or `RuntimeError`

`custom_exception_handler` (`common/exceptions/exception_handler.py`) recognises
exactly four things, in this order:

1. `BaseApplicationException` → its own `status_code` and message
2. `Http404` → 404
3. Django's `ValidationError` → 400
4. Anything DRF's own handler recognises (i.e. an `APIException`)

A bare `ValueError`, a `RuntimeError`, or any plain `Exception` subclass matches
none of them. DRF's handler returns `None` for these, so they fall through to
the catch-all:

```python
logger.exception("Unhandled exception", exc_info=exc)
return Response({"message": "Internal server error", "code": 500}, status=500)
```

The result is a **500 with the real cause visible only in the logs**, for what
is usually a client error. Django does not rescue this either — it special-cases
only `Http404`, `PermissionDenied` and `SuspiciousOperation`.

So:

```python
# WRONG — becomes a 500 saying "Internal server error"
if not code:
    raise ValueError("Permission code cannot be empty")

# RIGHT — becomes a 400 carrying the message
if not code:
    raise ValidationException("Permission code cannot be empty")
```

This applies to entity `__post_init__`/`validate()` in particular. Entities are
constructed inside `DataclassSerializer.to_internal_value()`, so an entity that
raises `ValueError` fails during `serializer.is_valid()` — inside the view,
where nothing catches it.

**Do not paper over it in the caller.** A `try: ... except ValueError as e: raise
ValidationException(str(e))` wrapper works but has to be repeated at every call
site, and the one that gets forgotten is a 500 in production. Raise the right
type where the rule lives.

Catching a stdlib `ValueError` is still correct — `int()` on user input, base64
decoding — as long as what you raise in its place is a domain exception:

```python
try:
    return int(urlsafe_base64_decode(uidb64).decode())
except (TypeError, ValueError, OverflowError) as exc:
    raise InvalidResetLinkException() from exc
```

`assert` is subject to the same rule and is worse: it is stripped entirely under
`python -O`.

---

## Generic Exceptions

Located in `common/exceptions.py`

### 400 - Client Errors (Bad Request)

#### `BadRequestException`
```python
# Use when request is malformed
raise BadRequestException("Invalid request format")
raise BadRequestException()  # Uses default message
```

#### `ValidationException`
```python
# Use when data validation fails
raise ValidationException("Email format is invalid")
raise ValidationException("Age must be greater than 0")
```

#### `InvalidInputException`
```python
# Use when input data is invalid
raise InvalidInputException("Invalid date format")
```

#### `MissingFieldException`
```python
# Use when required field is missing
raise MissingFieldException("Email field is required")
```

#### `PasswordMismatchException`
```python
# Use when passwords don't match
raise PasswordMismatchException()
raise PasswordMismatchException("Password and confirmation do not match")
```

#### `WeakPasswordException`
```python
# Use when password doesn't meet requirements
raise WeakPasswordException()
raise WeakPasswordException("Password must be at least 8 characters")
```

#### `InvalidEmailException`
```python
# Use when email format is invalid
raise InvalidEmailException()
raise InvalidEmailException("Please provide a valid email address")
```

### 401 - Authentication Errors (Unauthorized)

#### `UnauthorizedException`
```python
# Use when user is not authenticated
raise UnauthorizedException("Please login to continue")
```

#### `InvalidCredentialsException`
```python
# Use when login fails
raise InvalidCredentialsException("Invalid email or password")
```

#### `InvalidTokenException`
```python
# Use when token is invalid
raise InvalidTokenException("Invalid reset token")
raise InvalidTokenException("JWT token is malformed")
```

#### `ExpiredTokenException`
```python
# Use when token has expired
raise ExpiredTokenException("Reset link has expired")
raise ExpiredTokenException("Session has timed out")
```

### 403 - Authorization Errors (Forbidden)

#### `ForbiddenException`
```python
# Use when user lacks permission
raise ForbiddenException("Admin access required")
raise ForbiddenException()
```

#### `AccountInactiveException`
```python
# Use when account is disabled
raise AccountInactiveException()
raise AccountInactiveException("Please verify your email")
```

#### `OperationNotAllowedException`
```python
# Use when operation violates business rules
raise OperationNotAllowedException("Cannot delete active user")
```

### 404 - Not Found

#### `ObjectNotFoundException`
```python
# Use when any object is not found
raise ObjectNotFoundException("User not found")
raise ObjectNotFoundException("Profile with ID 123 not found")
raise ObjectNotFoundException("Token not found")
```

#### `NotFoundException` (alias)
```python
# Backward compatible alias
raise NotFoundException("Resource not found")
```

### 409 - Conflict

#### `ConflictException`
```python
# Use when there's a data conflict
raise ConflictException("Username already exists")
```

#### `AlreadyExistsException`
```python
# Use when resource already exists
raise AlreadyExistsException("User with this email already exists")
```

#### `DuplicateEntryException`
```python
# Use for duplicate key violations
raise DuplicateEntryException("Username already taken")
```

### 413 - Payload Too Large

#### `PayloadTooLargeException`
```python
# Use when an upload exceeds its configured size limit
raise PayloadTooLargeException("Image exceeds the 5MB limit")
```

Deliberately not a `ValidationException`. An oversize upload is retryable with
a smaller file; a rejected MIME type or a malformed field is not, and a client
should be able to tell them apart without matching on the message text.

The limits are `DOCUMENT_MAX_FILE_SIZE` and `MAX_IMAGE_UPLOAD_SIZE` in
`config/settings.py`. `document`'s `FileTooLargeException` inherits this (it
used to inherit `ValidationException` and answer 400), and every image upload
path goes through `common.utils.ensure_image_within_limit`.

Note nginx also caps request bodies (`NGINX_MAX_BODY_SIZE`), and *its* 413 is
an HTML error page, not this shape. That cap is kept above the application's —
Django refuses to boot otherwise — so a normal client never reaches it. See
`docs/SCALING.md` §7.

### 500 - Server Errors

#### `InternalServerException`
```python
# Use for unexpected server errors
raise InternalServerException("Database connection failed")
```

#### `DatabaseException`
```python
# Use for database operation failures
raise DatabaseException("Failed to save user data")
```

#### `NotImplementedException`
```python
# Use for unimplemented features
raise NotImplementedException("This feature is coming soon")
```

### 503 - Service Unavailable

#### `ServiceUnavailableException`
```python
# Use when service is temporarily down
raise ServiceUnavailableException("Email service is unavailable")
```

---

## Creating Domain-Specific Exceptions

Domain-specific exceptions inherit from generic exceptions and provide domain context.

### Example: User Domain Exceptions

```python
from common.exceptions import (
    ObjectNotFoundException,
    ConflictException,
    UnauthorizedException,
)


class UserNotFoundException(ObjectNotFoundException):
    """User not found"""

    message = "User not found"


class UserAlreadyExistsException(ConflictException):
    """Username already taken"""

    message = "Username already exists"


class InvalidCredentialsException(UnauthorizedException):
    """Login failed"""

    message = "Invalid email or password"
```

### Why Use Domain-Specific Exceptions?

1. **Clarity** - Clear what domain the error belongs to
2. **Customization** - Can add domain-specific behavior
3. **Type Safety** - Can catch specific exceptions
4. **Documentation** - Self-documenting code

---

## Usage Patterns

### Pattern 1: Use Default Message

```python
raise ObjectNotFoundException()
# Returns: {"message": "Object not found", "code": 404}
```

### Pattern 2: Override Message

```python
raise ObjectNotFoundException("User with ID 123 not found")
# Returns: {"message": "User with ID 123 not found", "code": 404}
```

### Pattern 3: Domain-Specific Exception

```python
from user.domain.error.errors import UserNotFoundException

raise UserNotFoundException()
# Returns: {"message": "User not found", "code": 404}
```

### Pattern 4: Domain Exception with Custom Message

```python
from user.domain.error.errors import UserNotFoundException

raise UserNotFoundException(f"User with ID {user_id} not found")
# Returns: {"message": "User with ID 123 not found", "code": 404}
```

---

## Best Practices

### ✅ DO

```python
# Use specific exceptions
raise ObjectNotFoundException("User not found")

# Use generic exceptions for common cases
raise ValidationException("Email format is invalid")


# Create domain exceptions for domain-specific errors
class UserNotFoundException(ObjectNotFoundException):
    message = "User not found"


# Override message when needed
raise ObjectNotFoundException(f"User {user_id} not found")
```

### ❌ DON'T

```python
# Don't use generic Exception
raise Exception("User not found")  # BAD


# Don't use wrong status code
class CustomException(BaseApplicationException):
    status_code = 404  # If it's validation error, use 400!


# Don't create unnecessary domain exceptions
# If ObjectNotFoundException works, use it!
class CustomObjectNotFoundException(ObjectNotFoundException):
    message = "Object not found"  # Unnecessary!
```

---

## Exception Flow

```
Client Request
    ↓
View/Endpoint
    ↓
Use Case (raises exception)
    ↓
Exception Handler (common/exception_handler.py)
    ↓
JSON Response {"message": "...", "code": 404}
```

---

## Quick Reference Table

| Exception | Status | Use When |
|-----------|--------|----------|
| `BadRequestException` | 400 | Malformed request |
| `ValidationException` | 400 | Data validation fails |
| `InvalidInputException` | 400 | Invalid input format |
| `MissingFieldException` | 400 | Required field missing |
| `PasswordMismatchException` | 400 | Passwords don't match |
| `WeakPasswordException` | 400 | Password too weak |
| `InvalidEmailException` | 400 | Invalid email format |
| `UnauthorizedException` | 401 | Not authenticated |
| `InvalidCredentialsException` | 401 | Login failed |
| `InvalidTokenException` | 401 | Token invalid |
| `ExpiredTokenException` | 401 | Token expired |
| `ForbiddenException` | 403 | No permission |
| `AccountInactiveException` | 403 | Account disabled |
| `OperationNotAllowedException` | 403 | Operation not permitted |
| `ObjectNotFoundException` | 404 | Object not found |
| `NotFoundException` | 404 | Resource not found |
| `ConflictException` | 409 | Resource conflict |
| `AlreadyExistsException` | 409 | Already exists |
| `DuplicateEntryException` | 409 | Duplicate entry |
| `InternalServerException` | 500 | Server error |
| `DatabaseException` | 500 | Database error |
| `NotImplementedException` | 500 | Not implemented |
| `ServiceUnavailableException` | 503 | Service down |

---

## Examples from the Codebase

### User Not Found
```python
from common.exceptions import ObjectNotFoundException


def get_user(user_id: int):
    user = User.objects.filter(id=user_id).first()
    if not user:
        raise ObjectNotFoundException(f"User with ID {user_id} not found")
    return user
```

### Validation Error
```python
from common.exceptions import ValidationException


def validate_email(email: str):
    if "@" not in email:
        raise ValidationException("Invalid email format")
```

### Authentication Error
```python
from common.exceptions import InvalidCredentialsException


def login(username: str, password: str):
    user = authenticate(username=username, password=password)
    if not user:
        raise InvalidCredentialsException("Invalid email or password")
    return user
```

### Permission Error
```python
from common.exceptions import ForbiddenException


def delete_user(user_id: int, current_user):
    if not current_user.is_admin:
        raise ForbiddenException("Admin access required")
    # Delete logic...
```

---

## Testing Exceptions

```python
import pytest
from common.exceptions import ObjectNotFoundException


def test_user_not_found():
    with pytest.raises(ObjectNotFoundException) as exc_info:
        get_user(999)

    assert exc_info.value.status_code == 404
    assert "not found" in str(exc_info.value.message).lower()
```

---

## See Also

- `common/exceptions.py` - All generic exceptions
- `common/exception_handler.py` - Exception handler
- `user/domain/error/errors.py` - User domain exceptions
