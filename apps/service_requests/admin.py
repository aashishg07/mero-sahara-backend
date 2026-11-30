from django.contrib.gis import admin

from .models import Quotation, QuotationApproval, RequestEvent, ServiceRequest

admin.site.register(ServiceRequest, admin.GISModelAdmin)
admin.site.register(Quotation)
admin.site.register(QuotationApproval)
admin.site.register(RequestEvent)
