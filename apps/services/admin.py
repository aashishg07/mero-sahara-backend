from django.contrib.gis import admin

from .models import PlatformConfig, Service, ServiceArea, ServiceCategory, ServiceRate

admin.site.register(ServiceArea, admin.GISModelAdmin)
admin.site.register(ServiceCategory)
admin.site.register(Service)
admin.site.register(ServiceRate)
admin.site.register(PlatformConfig)
