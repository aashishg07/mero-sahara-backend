from django.contrib import admin

from user.models import UserProfile, UserRole


class UserProfileAdmin(admin.ModelAdmin):
    """Shows all users including soft-deleted ones."""

    def get_queryset(self, request):
        return self.model.objects.all_with_deleted()


class UserRoleAdmin(admin.ModelAdmin):
    """
    NOTE: assigning a role here writes only this table — it does NOT sync
    user.groups the way the API assignment path does, so has_perm() would not
    see it. Use POST /api/v1/roles/assign-user/ (or the admin console's
    Assign Role action) for real assignments; this is for inspection.
    """

    list_display = ["user", "role", "scope_type", "scope_id", "created_at"]
    list_filter = ["role", "scope_type"]
    search_fields = ["user__username", "user__email", "role__name"]
    ordering = ["-created_at"]
    raw_id_fields = ["user", "role"]


admin.site.register(UserProfile, UserProfileAdmin)
admin.site.register(UserRole, UserRoleAdmin)
