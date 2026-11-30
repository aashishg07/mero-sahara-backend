from django.conf import settings
from django.db import models

from common.exceptions import OperationNotAllowedException


class AuditLog(models.Model):
    """Append-only record of a sensitive action (SRS §10.8).

    Rows are immutable: update and delete raise. The admin is read-only and no
    API writes one directly — only `audit.record()` does.
    """

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    action = models.CharField(max_length=100, db_index=True)
    entity_type = models.CharField(max_length=100)
    entity_id = models.CharField(max_length=64)
    old_values = models.JSONField(null=True, blank=True)
    new_values = models.JSONField(null=True, blank=True)
    note = models.CharField(max_length=500, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [models.Index(fields=["entity_type", "entity_id"], name="audit_entity_idx")]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise OperationNotAllowedException("Audit records are immutable")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise OperationNotAllowedException("Audit records cannot be deleted")

    def __str__(self):
        return f"{self.action} {self.entity_type}:{self.entity_id}"
