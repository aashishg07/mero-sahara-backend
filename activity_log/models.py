from django.conf import settings
from django.db import models


class ActivityLog(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="activity_logs",
        null=True,
        blank=True,
    )
    user_username = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=100, db_index=True)
    message = models.TextField()
    before_data = models.JSONField(null=True, blank=True)
    current_data = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "-created_at"], name="activity_user_created_idx"),
            models.Index(fields=["action", "-created_at"], name="activity_action_created_idx"),
        ]

    def __str__(self):
        username = self.user_username if self.user_username else "Unknown User"
        return f"{self.action} by {username} at {self.created_at}"
