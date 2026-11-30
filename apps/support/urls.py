from django.urls import path

from .views import AdminTicketViewSet, TicketViewSet

U = TicketViewSet.as_view
A = AdminTicketViewSet.as_view
urlpatterns = [
    path("support/tickets/", U({"get": "list", "post": "create"}), name="support-tickets"),
    path("support/tickets/<int:pk>/", U({"get": "retrieve"}), name="support-ticket-item"),
    path(
        "support/tickets/<int:pk>/messages/", U({"post": "message"}), name="support-ticket-messages"
    ),
    path("support/tickets/<int:pk>/close/", U({"post": "close"}), name="support-ticket-close"),
    path("admin/support/tickets/", A({"get": "list"}), name="admin-support-tickets"),
    path(
        "admin/support/tickets/<int:pk>/",
        A({"get": "retrieve", "patch": "partial_update"}),
        name="admin-support-ticket-item",
    ),
    path(
        "admin/support/tickets/<int:pk>/messages/",
        A({"post": "message"}),
        name="admin-support-ticket-messages",
    ),
]
