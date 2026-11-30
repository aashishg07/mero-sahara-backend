from django.urls import path

from .views import InvitationViewSet

V = InvitationViewSet.as_view
urlpatterns = [
    path(
        "families/<int:family_id>/invitations/",
        V({"get": "family_history", "post": "create"}),
        name="family-invitations",
    ),
    path("families/invitations/", V({"get": "mine"}), name="my-invitations"),
    path("families/invitations/preview/", V({"get": "preview"}), name="invitation-preview"),
    path("families/invitations/accept/", V({"post": "accept"}), name="invitation-accept"),
    path("families/invitations/reject/", V({"post": "reject"}), name="invitation-reject"),
    path("families/invitations/<int:pk>/revoke/", V({"post": "revoke"}), name="invitation-revoke"),
    path("families/invitations/<int:pk>/resend/", V({"post": "resend"}), name="invitation-resend"),
]
