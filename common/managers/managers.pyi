# Type stubs for common/managers.py
# This file provides type hints for IDE support (Pylance, mypy, etc.)

from typing import TypeVar

from django.db import models

_T = TypeVar("_T", bound=models.Model)

class SoftDeleteQuerySet(models.QuerySet[_T]):
    """QuerySet that filters out soft-deleted records by default."""

    def active(self) -> SoftDeleteQuerySet[_T]:
        """Get only non-deleted (active) records."""
        ...

    def deleted(self) -> SoftDeleteQuerySet[_T]:
        """Get only soft-deleted records."""
        ...

    def with_deleted(self) -> SoftDeleteQuerySet[_T]:
        """Get all records including soft-deleted ones."""
        ...

class SoftDeleteManager(models.Manager[_T]):
    """
    Manager that automatically excludes soft-deleted records in all queries.

    Custom methods:
    - all_with_deleted(): Get all records including deleted
    - deleted_only(): Get only deleted records
    """

    def get_queryset(self) -> SoftDeleteQuerySet[_T]:
        """Default queryset automatically filters out soft-deleted records."""
        ...

    def all_with_deleted(self) -> models.QuerySet[_T]:
        """Get all records including soft-deleted ones."""
        ...

    def deleted_only(self) -> models.QuerySet[_T]:
        """Get only soft-deleted records."""
        ...
