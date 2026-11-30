from django.contrib import admin

from .models import Family, FamilyMembership, FamilyPermission

admin.site.register(Family)
admin.site.register(FamilyMembership)
admin.site.register(FamilyPermission)
