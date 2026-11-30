from django.urls import path

from .views import AdminEmergencyViewSet, EmergencyViewSet

U = EmergencyViewSet.as_view
A = AdminEmergencyViewSet.as_view
urlpatterns = [
    path("emergencies/", U({"get": "list", "post": "create"}), name="emergencies"),
    path("emergencies/disclaimer/", U({"get": "disclaimer"}), name="emergency-disclaimer"),
    path("emergencies/<int:pk>/", U({"get": "retrieve"}), name="emergency-item"),
    path(
        "parents/<int:pk>/emergency-reports/",
        U({"post": "report_for_parent"}),
        name="parent-emergency-reports",
    ),
    path("admin/emergencies/", A({"get": "list"}), name="admin-emergencies"),
    path("admin/emergencies/<int:pk>/", A({"get": "retrieve"}), name="admin-emergency-item"),
    path(
        "admin/emergencies/<int:pk>/actions/", A({"post": "action"}), name="admin-emergency-actions"
    ),
]
