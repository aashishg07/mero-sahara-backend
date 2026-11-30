from django.contrib.gis import admin

from .models import Assistant, AssistantDocument, AssistantRate, AssistantSkill

admin.site.register(Assistant, admin.GISModelAdmin)
admin.site.register(AssistantSkill)
admin.site.register(AssistantDocument)
admin.site.register(AssistantRate)
