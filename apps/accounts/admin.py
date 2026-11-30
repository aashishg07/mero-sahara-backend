from django.contrib import admin

from .models import AccountProfile


@admin.register(AccountProfile)
class AccountProfileAdmin(admin.ModelAdmin):
    list_display = ("full_name", "user_type", "phone_number", "is_phone_verified")
    list_filter = ("user_type",)
    search_fields = ("full_name", "phone_number", "user__email")
