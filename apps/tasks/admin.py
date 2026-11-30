from django.contrib.gis import admin

from .models import Task, TaskAttachment, TaskEvent, TaskLocation

admin.site.register(Task, admin.GISModelAdmin)
admin.site.register(TaskEvent)
admin.site.register(TaskAttachment)
admin.site.register(TaskLocation)
