"""
Soft Delete Implementation for Django Models.

Provides custom managers and querysets that automatically exclude soft-deleted records.
Allows safe, reversible deletion while preserving data integrity.
"""

from django.db import models


class SoftDeleteQuerySet(models.QuerySet):
    """
    QuerySet returned by SoftDeleteManager — already filtered to
    is_deleted=False.

    The three methods below are for chaining off an already-filtered queryset.
    The documented entry points are the *manager's* — `Model.objects.all()`,
    `.all_with_deleted()`, `.deleted_only()` (see SoftDeleteManager and
    .claude/rules/common-utils.md). Prefer those; these exist because a
    QuerySet subclass needs them to stay chainable, and `with_deleted()` here
    is a no-op precisely because the manager already applied the filter.
    """

    def active(self):
        """Get only non-deleted (active) records."""
        return self.filter(is_deleted=False)

    def deleted(self):
        """Get only soft-deleted records."""
        return self.filter(is_deleted=True)

    def with_deleted(self):
        """Get all records including soft-deleted ones."""
        return self


class SoftDeleteManager(models.Manager):
    """
    Manager that automatically excludes soft-deleted records in all queries.

    Usage:
        class MyModel(models.Model):
            is_deleted = models.BooleanField(default=False)
            objects = SoftDeleteManager()

        # Normal queries exclude deleted records
        active_records = MyModel.objects.all()  # Only non-deleted

        # Explicitly get deleted records
        deleted_records = MyModel.objects.deleted_only()

        # Get all including deleted
        all_records = MyModel.objects.all_with_deleted()
    """

    def get_queryset(self):
        """
        Default queryset automatically filters out soft-deleted records.

        Returns:
            SoftDeleteQuerySet: QuerySet that excludes is_deleted=True records
        """
        return SoftDeleteQuerySet(self.model, using=self._db).filter(is_deleted=False)

    def all_with_deleted(self):
        """
        Get all records including soft-deleted ones.

        Useful for admin panels, recovery operations, and exports.

        Returns:
            QuerySet: All records including deleted
        """
        return super().get_queryset()

    def deleted_only(self):
        """
        Get only soft-deleted records.

        Useful for:
        - Admin recovery interface
        - Showing deleted items for restoration
        - Audit logs

        Returns:
            QuerySet: Only soft-deleted records (is_deleted=True)
        """
        return super().get_queryset().filter(is_deleted=True)
