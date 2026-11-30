from django.urls import path

from .views import AdminInvoiceViewSet, InvoiceViewSet

U = InvoiceViewSet.as_view
A = AdminInvoiceViewSet.as_view
urlpatterns = [
    path("invoices/", U({"get": "list"}), name="invoices"),
    path("invoices/<int:pk>/", U({"get": "retrieve"}), name="invoice-item"),
    path("invoices/<int:pk>/download/", U({"get": "download"}), name="invoice-download"),
    path("tasks/<int:task_id>/invoice/", U({"get": "by_task"}), name="task-invoice"),
    path("admin/invoices/", A({"get": "list"}), name="admin-invoices"),
    path("admin/invoices/<int:pk>/", A({"get": "retrieve"}), name="admin-invoice-item"),
    path(
        "admin/invoices/<int:pk>/download/", A({"get": "download"}), name="admin-invoice-download"
    ),
    path("admin/tasks/<int:task_id>/invoice/", A({"post": "generate"}), name="admin-task-invoice"),
]
