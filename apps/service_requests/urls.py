from django.urls import path

from .views import AdminRequestViewSet, AssistantJobViewSet, RequestViewSet

U = RequestViewSet.as_view
A = AdminRequestViewSet.as_view
J = AssistantJobViewSet.as_view
urlpatterns = [
    path("requests/", U({"get": "list", "post": "create"}), name="requests"),
    path("requests/estimate/", U({"get": "estimate"}), name="request-estimate"),
    path("requests/<int:pk>/offer/", U({"post": "change_offer"}), name="request-change-offer"),
    path(
        "requests/<int:pk>/offers/<int:offer_id>/accept/",
        U({"post": "accept_offer"}),
        name="request-offer-accept",
    ),
    path(
        "requests/<int:pk>/offers/<int:offer_id>/decline/",
        U({"post": "decline_offer"}),
        name="request-offer-decline",
    ),
    # Open job board (assistants)
    path("assistant/open-requests/", J({"get": "list"}), name="assistant-open-requests"),
    path(
        "assistant/open-requests/<int:pk>/", J({"get": "retrieve"}), name="assistant-open-request"
    ),
    path(
        "assistant/open-requests/<int:pk>/accept/",
        J({"post": "accept"}),
        name="assistant-open-accept",
    ),
    path(
        "assistant/open-requests/<int:pk>/counter/",
        J({"post": "counter"}),
        name="assistant-open-counter",
    ),
    path(
        "assistant/open-requests/<int:pk>/withdraw/",
        J({"post": "withdraw"}),
        name="assistant-open-withdraw",
    ),
    path(
        "requests/<int:pk>/", U({"get": "retrieve", "patch": "partial_update"}), name="request-item"
    ),
    path("requests/<int:pk>/submit/", U({"post": "submit"}), name="request-submit"),
    path("requests/<int:pk>/cancel/", U({"post": "cancel"}), name="request-cancel"),
    path(
        "requests/<int:pk>/approve-quotation/",
        U({"post": "approve_quotation"}),
        name="request-approve-quotation",
    ),
    path(
        "requests/<int:pk>/reject-quotation/",
        U({"post": "reject_quotation"}),
        name="request-reject-quotation",
    ),
    path("requests/<int:pk>/quotations/", U({"get": "quotations"}), name="request-quotations"),
    path(
        "requests/<int:pk>/attachments/",
        U({"get": "attachments", "post": "attachments"}),
        name="request-attachments",
    ),
    path("admin/requests/", A({"get": "list"}), name="admin-requests"),
    path("admin/requests/<int:pk>/", A({"get": "retrieve"}), name="admin-request-item"),
    path("admin/requests/<int:pk>/review/", A({"post": "review"}), name="admin-request-review"),
    path("admin/requests/<int:pk>/clarify/", A({"post": "clarify"}), name="admin-request-clarify"),
    path("admin/requests/<int:pk>/reject/", A({"post": "reject"}), name="admin-request-reject"),
    path("admin/requests/<int:pk>/quote/", A({"post": "quote"}), name="admin-request-quote"),
    path(
        "admin/requests/<int:pk>/quotations/",
        A({"get": "quotations"}),
        name="admin-request-quotations",
    ),
    path(
        "admin/requests/<int:pk>/quotations/<int:quotation_id>/send/",
        A({"post": "quote_send"}),
        name="admin-quotation-send",
    ),
    path(
        "admin/requests/<int:pk>/suggested-assistants/",
        A({"get": "suggested_assistants"}),
        name="admin-request-suggested",
    ),
    path(
        "admin/requests/<int:pk>/convert-to-task/",
        A({"post": "convert_to_task"}),
        name="admin-request-convert",
    ),
]
