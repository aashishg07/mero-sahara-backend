from django.urls import path

from .views import ParentViewSet

V = ParentViewSet.as_view
urlpatterns = [
    path("parents/", V({"get": "list", "post": "create"}), name="parents"),
    path(
        "parents/<int:pk>/", V({"get": "retrieve", "patch": "partial_update"}), name="parent-item"
    ),
    path(
        "parents/<int:pk>/family-members/",
        V({"get": "family_members"}),
        name="parent-family-members",
    ),
    path("parents/<int:pk>/families/", V({"post": "link_family"}), name="parent-link-family"),
    path(
        "parents/<int:pk>/access/",
        V({"get": "access_list", "post": "access_grant"}),
        name="parent-access",
    ),
    path(
        "parents/<int:pk>/access/<int:access_id>/",
        V({"patch": "access_update", "delete": "access_revoke"}),
        name="parent-access-item",
    ),
    path(
        "parents/<int:pk>/emergency-contacts/",
        V({"get": "contacts", "post": "contact_add"}),
        name="parent-contacts",
    ),
    path(
        "parents/<int:pk>/emergency-contacts/<int:contact_id>/",
        V({"patch": "contact_update", "delete": "contact_delete"}),
        name="parent-contact-item",
    ),
]
