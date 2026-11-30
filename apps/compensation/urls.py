from django.urls import path

from .views import AdminCompensationViewSet, AssistantEarningsViewSet

E = AssistantEarningsViewSet.as_view
A = AdminCompensationViewSet.as_view
urlpatterns = [
    path("assistant/earnings/", E({"get": "earnings"}), name="assistant-earnings"),
    path("assistant/compensations/", E({"get": "compensations"}), name="assistant-compensations"),
    path(
        "assistant/compensations/<int:pk>/",
        E({"get": "compensation"}),
        name="assistant-compensation-item",
    ),
    path("assistant/payouts/", E({"get": "payouts"}), name="assistant-payouts"),
    path("admin/compensations/", A({"get": "compensations"}), name="admin-compensations"),
    path(
        "admin/compensations/<int:pk>/", A({"get": "compensation"}), name="admin-compensation-item"
    ),
    path("admin/payouts/", A({"get": "payouts", "post": "payout_create"}), name="admin-payouts"),
    path(
        "admin/payouts/<int:pk>/mark-paid/", A({"post": "mark_paid"}), name="admin-payout-mark-paid"
    ),
    path("admin/payouts/<int:pk>/cancel/", A({"post": "cancel"}), name="admin-payout-cancel"),
]
