from django.urls import path

from .views import AdminReportViewSet

R = AdminReportViewSet.as_view
urlpatterns = [
    path("admin/dashboard/", R({"get": "dashboard"}), name="admin-dashboard"),
    path("admin/reports/", R({"get": "index"}), name="admin-reports"),
    path("admin/reports/<str:name>/", R({"get": "report"}), name="admin-report"),
]
