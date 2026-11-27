from django.contrib import admin

from geodata.models import District, Municipality, Province, Ward

admin.site.register(Province)
admin.site.register(District)
admin.site.register(Municipality)
admin.site.register(Ward)
