from django.contrib.gis import admin

from .models import EmergencyContact, Parent, ParentFamily, ParentUserAccess

admin.site.register(Parent, admin.GISModelAdmin)
admin.site.register(ParentFamily)
admin.site.register(ParentUserAccess)
admin.site.register(EmergencyContact)
