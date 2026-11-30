from django.contrib import admin

from .models import AssistantPayout, Compensation, CompensationAdjustment

admin.site.register(Compensation)
admin.site.register(CompensationAdjustment)
admin.site.register(AssistantPayout)
