from django.contrib import admin

from .models import SupportMessage, SupportTicket, TicketEvent

admin.site.register(SupportTicket)
admin.site.register(SupportMessage)
admin.site.register(TicketEvent)
