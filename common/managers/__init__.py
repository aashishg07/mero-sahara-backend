"""
Common Managers Module

Provides custom managers for Django models, including soft delete functionality.
"""

from .managers import SoftDeleteManager, SoftDeleteQuerySet

__all__ = [
    "SoftDeleteManager",
    "SoftDeleteQuerySet",
]
