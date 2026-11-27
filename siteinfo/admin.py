from django.contrib import admin

from siteinfo.models import SiteInfo, SiteInfoAsset


class SiteInfoAssetInline(admin.TabularInline):
    model = SiteInfoAsset
    extra = 0


class SiteInfoAdmin(admin.ModelAdmin):
    """Singleton (pk=1) — add/delete disabled to match SiteInfo.delete()'s own guard."""

    inlines = [SiteInfoAssetInline]

    def has_add_permission(self, request):
        return not SiteInfo.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(SiteInfo, SiteInfoAdmin)
