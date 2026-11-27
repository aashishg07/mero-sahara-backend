# Common Module Structure

This document explains the reorganized structure of the `common/` module.

## Overview

The `common/` module provides shared utilities, exceptions, managers, and geospatial/chart helpers used across the application.

- **chart/** - Chart data utilities
- **decorators/** - Custom decorators (permission checks)
- **exceptions/** - Exception classes and error handling
- **geojson/** - GeoJSON response utilities
- **managers/** - Django model managers
- **tile/** - Mapbox Vector Tile (MVT) utilities
- **utils/** - Utility functions, models, and helpers

## Directory Structure

```
common/
├── __init__.py                  # Main module with backward compatibility
├── pagination.py                # Backward compatibility shim (deprecated)
│
├── chart/                       # Chart data utilities
│   ├── chart_entity.py          # Chart data entity/types
│   └── charts.py                # Chart data builder helpers
│
├── decorators/                  # Custom decorators
│   ├── __init__.py
│   └── permission_decorator.py  # Permission check decorators
│
├── exceptions/                  # Exception handling
│   ├── __init__.py
│   ├── exceptions.py            # Generic exception classes
│   └── exception_handler.py    # DRF exception handler
│
├── geojson/                     # GeoJSON utilities
│   ├── __init__.py
│   └── geojson.py               # Dynamic GeoJSON endpoint helpers
│
├── managers/                    # Django managers
│   ├── __init__.py
│   ├── managers.py              # Soft delete manager
│   ├── managers.pyi             # Type stubs
│   └── user_manager.py          # Custom user manager
│
├── tile/                        # Vector tile utilities
│   ├── __init__.py
│   └── tile.py                  # Mapbox MVT endpoint helpers
│
└── utils/                       # Utilities
    ├── __init__.py
    ├── models.py                # Common model classes (DateTimeStamp)
    ├── pagination.py            # DRF pagination
    └── email_context.py         # Email branding context
```

## Modules

### 1. Exceptions (`common/exceptions/`)

Generic exception classes that can be used across the entire application.

**Files:**
- `exceptions.py` - 23 exception classes with consistent HTTP status codes
- `exception_handler.py` - Django REST Framework exception handler

**Usage:**
```python
# Recommended: Import from submodule
from common.exceptions import ObjectNotFoundException, ValidationException

# Also works: Import from main common module
from common import ObjectNotFoundException, ValidationException

# Exception categories:
# 400 - BadRequestException, ValidationException, etc.
# 401 - UnauthorizedException, InvalidTokenException, etc.
# 403 - ForbiddenException, AccountInactiveException, etc.
# 404 - ObjectNotFoundException, NotFoundException
# 409 - ConflictException, AlreadyExistsException, etc.
# 500 - InternalServerException, DatabaseException, etc.
# 503 - ServiceUnavailableException
```

**Documentation:** See [EXCEPTIONS.md](EXCEPTIONS.md)

### 2. Managers (`common/managers/`)

Custom Django model managers for enhanced functionality.

**Files:**
- `managers.py` - SoftDeleteManager and SoftDeleteQuerySet
- `managers.pyi` - Type hints for managers
- `user_manager.py` - UserManager for custom user model

**Usage:**
```python
# Import from submodule
from common.managers import SoftDeleteManager, UserManager

# Or from main common module
from common import SoftDeleteManager, UserManager


# Use in models
class MyModel(models.Model):
    # ... fields ...
    objects = SoftDeleteManager()


class User(AbstractUser):
    objects = UserManager()
```

### 3. Utils (`common/utils/`)

Utility functions, models, and helpers used across the application.

**Files:**
- `models.py` - DateTimeStamp abstract model for timestamp fields
- `pagination.py` - CustomPagination for DRF
- `email_context.py` - Email branding context helper
- `client_ip.py` - Real client IP resolution + superuser IP allowlist check
- `image_service.py` - `ImageService`: EXIF strip + resize for uploaded images. Shared by `user/` (profile photos), `siteinfo/` (logo + assets), and available to `document/` for image-type file uploads — one PIL implementation, not one per module.
- `uploads.py` - `ensure_image_within_limit(file_obj)`: enforces `MAX_IMAGE_UPLOAD_SIZE`, raising `PayloadTooLargeException` (413). Called by `SafeImageField` (profile photos) and directly by the two `siteinfo` upload actions, which read straight off `request.FILES` and so bypass the field. Django caps nothing here on its own — `DATA_UPLOAD_MAX_MEMORY_SIZE` exempts file fields — so this is the only image size limit that exists.

**Usage:**
```python
# Import from submodule
from common.utils import DateTimeStamp, CustomPagination

# Or from main common module
from common import DateTimeStamp, CustomPagination


# DateTimeStamp - Use as base model
class MyModel(DateTimeStamp):
    name = models.CharField(max_length=100)
    # Automatically gets: created_at, updated_at (and ordering = -created_at).
    # NOT deleted_at — there is no such field. Soft delete is a separate
    # opt-in: is_deleted + SoftDeleteManager.


# CustomPagination - Use in viewsets
from common.utils.pagination import CustomPagination


class MyViewSet(viewsets.ModelViewSet):
    pagination_class = CustomPagination
```

## Backward Compatibility

All existing imports continue to work through the main `common/__init__.py` file:

```python
# Old style - still works
from common.exceptions import ObjectNotFoundException
from common.managers import SoftDeleteManager
from common import CustomPagination

# Old pagination import - still works (deprecated)
from common.pagination import CustomPagination
```

**Note:** The `common/pagination.py` compatibility shim is deprecated and will be removed in future versions. Use `common.utils.pagination` or `common` instead.

## Settings Configuration

Update your Django settings to use the new module paths:

```python
REST_FRAMEWORK = {
    # Exception handler (updated path)
    "EXCEPTION_HANDLER": "common.exceptions.exception_handler.custom_exception_handler",
    # Pagination (updated path)
    "DEFAULT_PAGINATION_CLASS": "common.utils.pagination.CustomPagination",
    # ... other settings
}
```

## Migration Guide

### For New Code

**Use the new structure:**
```python
# Exceptions
from common.exceptions import ObjectNotFoundException

# Managers
from common.managers import SoftDeleteManager

# Utils
from common.utils import DateTimeStamp, CustomPagination
```

### For Existing Code

**No changes required!** All existing imports work through backward compatibility.

However, we recommend updating to the new import style when convenient:

```python
# Before
from common.pagination import CustomPagination
from common.exceptions import ObjectNotFoundException

# After (preferred)
from common.utils.pagination import CustomPagination
from common.exceptions import ObjectNotFoundException

# Or simply
from common import CustomPagination, ObjectNotFoundException
```

## Benefits of New Structure

### 1. Better Organization
- Clear separation of concerns
- Easy to find specific functionality
- Logical grouping of related code

### 2. Improved Maintainability
- Smaller, focused modules
- Easier to understand and modify
- Better code navigation

### 3. Scalability
- Easy to add new utilities, managers, or exceptions
- Each subdirectory can grow independently
- Clear structure for new team members

### 4. Better Documentation
- Each module has its own purpose
- Easier to document and understand
- Clear API boundaries

## Quick Reference

| Old Import | New Import (Recommended) |
|------------|-------------------------|
| `from common.exceptions import ...` | `from common.exceptions import ...` (same) |
| `from common.managers import ...` | `from common.managers import ...` (same) |
| `from common.pagination import CustomPagination` | `from common.utils.pagination import CustomPagination` |
| `from common.utils import DateTimeStamp` | `from common.utils import DateTimeStamp` (same) |
| `from common import ...` | `from common import ...` (same, works for all) |

## Related Documentation

- [EXCEPTIONS.md](EXCEPTIONS.md) - Complete guide to exception system
- [API_REFERENCE.md](API_REFERENCE.md) - API documentation
- [ARCHITECTURE.md](ARCHITECTURE.md) - Clean architecture overview

## Additional Modules

### 4. Chart (`common/chart/`)

Helpers for building chart data responses (bar, line, pie, etc.).

**Files:**
- `chart_entity.py` - Data types/entities for chart responses
- `charts.py` - Chart data builder utilities

**Documentation:** See [CHART_IMPLEMENTATION.md](CHART_IMPLEMENTATION.md)

### 5. Decorators (`common/decorators/`)

Custom decorators for views and functions.

**Files:**
- `permission_decorator.py` - Permission check decorators for RBAC

**Usage:**
```python
from common.decorators import permission_required
```

### 6. GeoJSON (`common/geojson/`)

Utilities for building dynamic GeoJSON API responses from any Django QuerySet.

**Files:**
- `geojson.py` - GeoJSON response builder

**Documentation:** See [GEOJSON_IMPLEMENTATION.md](GEOJSON_IMPLEMENTATION.md)

### 7. Tile (`common/tile/`)

Mapbox Vector Tile (MVT) endpoint helpers for geospatial data.

**Files:**
- `tile.py` - MVT response builder

**Documentation:** See [VECTOR_TILE_IMPLEMENTATION.md](VECTOR_TILE_IMPLEMENTATION.md)

## Summary

The `common/` module contains:
- ✅ **chart/** - Chart data utilities
- ✅ **decorators/** - Permission decorators
- ✅ **exceptions/** - Exception classes and handler
- ✅ **geojson/** - GeoJSON response utilities
- ✅ **managers/** - Soft delete and user managers
- ✅ **tile/** - Vector tile utilities
- ✅ **utils/** - Models, pagination, email helpers
- ✅ Full backward compatibility

All existing code continues to work without changes!
