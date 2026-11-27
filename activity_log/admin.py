from django.contrib import admin

from activity_log.models import ActivityLog


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("action", "user", "created_at")
    list_filter = ("action", "created_at")
    search_fields = ("action", "message", "user__username", "user_username")
    readonly_fields = ("created_at",)
