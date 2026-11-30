from django.urls import path

from .views import AdminAssistantViewSet, AssistantSelfViewSet

S = AssistantSelfViewSet.as_view
A = AdminAssistantViewSet.as_view
urlpatterns = [
    path("assistants/register/", S({"post": "register"}), name="assistant-register"),
    path(
        "assistants/profile/", S({"get": "profile", "patch": "profile"}), name="assistant-profile"
    ),
    path("assistants/submit/", S({"post": "submit"}), name="assistant-submit"),
    path("assistants/verification/", S({"get": "verification"}), name="assistant-verification"),
    path(
        "assistants/documents/",
        S({"get": "documents", "post": "documents"}),
        name="assistant-documents",
    ),
    path(
        "assistants/documents/<int:pk>/",
        S({"delete": "document_delete"}),
        name="assistant-document-item",
    ),
    path(
        "assistants/documents/<int:pk>/url/",
        S({"get": "document_url"}),
        name="assistant-document-url",
    ),
    path(
        "assistants/availability/",
        S({"get": "availability", "patch": "availability"}),
        name="assistant-availability",
    ),
    path("admin/assistants/", A({"get": "list"}), name="admin-assistants"),
    path(
        "admin/assistants/<int:pk>/",
        A({"get": "retrieve", "patch": "partial_update"}),
        name="admin-assistant-item",
    ),
    path("admin/assistants/<int:pk>/verify/", A({"post": "verify"}), name="admin-assistant-verify"),
    path(
        "admin/assistants/<int:pk>/documents/<int:doc_id>/review/",
        A({"post": "review_document"}),
        name="admin-assistant-doc-review",
    ),
    path(
        "admin/assistants/<int:pk>/documents/<int:doc_id>/url/",
        A({"get": "document_url"}),
        name="admin-assistant-doc-url",
    ),
    path(
        "admin/assistants/<int:pk>/rates/",
        A({"get": "rates", "post": "rate_create"}),
        name="admin-assistant-rates",
    ),
]
