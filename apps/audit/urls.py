from django.urls import path

from .views import AdminAuditLogViewSet

urlpatterns = [
    path(
        "admin/audit-logs/", AdminAuditLogViewSet.as_view({"get": "list"}), name="admin-audit-logs"
    ),
]
