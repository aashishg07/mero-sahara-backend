from django.contrib import admin

from .models import FamilyInvitation


@admin.register(FamilyInvitation)
class InvitationAdmin(admin.ModelAdmin):
    list_display = ("family", "invited_email", "status", "expires_at")
    exclude = ("token_hash",)
