from django.urls import path

from .views import FamilyViewSet

urlpatterns = [
    path("families/", FamilyViewSet.as_view({"get": "list", "post": "create"}), name="families"),
    path(
        "families/permission-catalog/",
        FamilyViewSet.as_view({"get": "permission_catalog"}),
        name="family-permission-catalog",
    ),
    path(
        "families/<int:pk>/",
        FamilyViewSet.as_view({"get": "retrieve", "patch": "partial_update"}),
        name="family-item",
    ),
    path(
        "families/<int:pk>/members/",
        FamilyViewSet.as_view({"get": "members"}),
        name="family-members",
    ),
    path(
        "families/<int:pk>/members/<int:member_id>/",
        FamilyViewSet.as_view({"delete": "member_remove"}),
        name="family-member-item",
    ),
    path(
        "families/<int:pk>/members/<int:member_id>/permissions/",
        FamilyViewSet.as_view({"patch": "member_update"}),
        name="family-member-permissions",
    ),
]
