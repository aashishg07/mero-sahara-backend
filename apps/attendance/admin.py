from django.contrib import admin

from .models import WorkBreak, WorkingHoursAdjustment, WorkingHoursApproval, WorkSession

admin.site.register(WorkSession)
admin.site.register(WorkBreak)
admin.site.register(WorkingHoursApproval)
admin.site.register(WorkingHoursAdjustment)
