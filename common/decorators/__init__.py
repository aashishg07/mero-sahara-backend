"""
Decorators Module
Common decorators for permission checking and other cross-cutting concerns
"""

from .permission_decorator import require_permission, require_superuser

__all__ = [
    "require_permission",
    "require_superuser",
]
