from django.contrib import admin

from .models import Payment, PaymentWebhookEvent, Refund

admin.site.register(Payment)
admin.site.register(PaymentWebhookEvent)
admin.site.register(Refund)
