"""Admin for the organization/project hierarchy — ordinary models, ordinary admin."""

from django.contrib import admin

from tenancy.models import Organization, OrganizationRole, Project, Task


class OrganizationRoleInline(admin.TabularInline):
    model = OrganizationRole
    extra = 0
    raw_id_fields = ["role"]


class OrganizationAdmin(admin.ModelAdmin):
    inlines = [OrganizationRoleInline]
    list_display = ["id", "name", "created_at"]
    search_fields = ["name"]
    ordering = ["name"]


class ProjectAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "organization", "created_at"]
    list_filter = ["organization"]
    search_fields = ["name"]
    ordering = ["name"]
    raw_id_fields = ["organization"]


class OrganizationRoleAdmin(admin.ModelAdmin):
    list_display = ["organization", "role", "created_at"]
    list_filter = ["organization"]
    raw_id_fields = ["organization", "role"]


class TaskAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "project", "organization", "created_at"]
    list_filter = ["organization", "project"]
    search_fields = ["name"]
    ordering = ["name"]
    raw_id_fields = ["project", "organization"]


admin.site.register(Organization, OrganizationAdmin)
admin.site.register(Project, ProjectAdmin)
admin.site.register(OrganizationRole, OrganizationRoleAdmin)
admin.site.register(Task, TaskAdmin)
