from django.urls import path

from .views import AdminPaymentViewSet, PaymentViewSet, PaymentWebhookView

U = PaymentViewSet.as_view
A = AdminPaymentViewSet.as_view
urlpatterns = [
    path("payments/", U({"get": "list"}), name="payments"),
    path("payments/providers/", U({"get": "providers"}), name="payment-providers"),
    path("payments/initiate/", U({"post": "initiate"}), name="payment-initiate"),
    path("payments/verify/", U({"post": "verify"}), name="payment-verify"),
    path("payments/webhooks/<str:provider>/", PaymentWebhookView.as_view(), name="payment-webhook"),
    path("payments/<int:pk>/", U({"get": "retrieve"}), name="payment-item"),
    path("payments/<int:pk>/receipt/", U({"get": "receipt"}), name="payment-receipt"),
    path("payments/<int:pk>/refund/", U({"post": "refund"}), name="payment-refund"),
    path("invoices/<int:invoice_id>/payments/", U({"post": "initiate"}), name="invoice-payments"),
    path("admin/payments/", A({"get": "list"}), name="admin-payments"),
    path("admin/payments/<int:pk>/", A({"get": "retrieve"}), name="admin-payment-item"),
    path("admin/payments/<int:pk>/confirm/", A({"post": "confirm"}), name="admin-payment-confirm"),
    path(
        "admin/payments/<int:pk>/reverify/", A({"post": "reverify"}), name="admin-payment-reverify"
    ),
    path("admin/refunds/", A({"get": "refunds"}), name="admin-refunds"),
    path(
        "admin/refunds/<int:pk>/decide/", A({"post": "refund_decide"}), name="admin-refund-decide"
    ),
]
