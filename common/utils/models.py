"""
Common utility models for reuse across the application.
"""

from django.db import models


class DateTimeStamp(models.Model):
    """
    Abstract base model supplying creation/modification timestamps.

    Usage:
        class MyModel(DateTimeStamp):
            name = models.CharField(max_length=100)

    Fields:
        created_at: Auto-set when the object is created
        updated_at: Auto-updated when the object is modified

    Also sets ordering = ("-created_at",), so an inheriting model gets a
    deterministic default order without declaring one.

    Soft delete is NOT part of this mixin — there is no `deleted_at` column
    (this docstring used to claim one). A model that needs it declares
    `is_deleted = models.BooleanField(default=False, db_index=True)` and
    `objects = SoftDeleteManager()`; see common/managers/managers.py.
    """

    created_at = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, blank=True, null=True)

    class Meta:
        abstract = True
        ordering = ("-created_at",)
