from django.contrib.gis import admin

from .models import EmergencyIncident, EmergencyIncidentAction

admin.site.register(EmergencyIncident, admin.GISModelAdmin)
admin.site.register(EmergencyIncidentAction)
