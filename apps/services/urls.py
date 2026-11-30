from django.urls import path

from common.drf import crud_urls

from .views import (
    AdminCategoryViewSet,
    AdminPlatformConfigViewSet,
    AdminServiceAreaViewSet,
    AdminServiceRateViewSet,
    AdminServiceViewSet,
    CatalogViewSet,
)

urlpatterns = [
    path(
        "services/categories/",
        CatalogViewSet.as_view({"get": "categories"}),
        name="catalog-categories",
    ),
    path("services/areas/", CatalogViewSet.as_view({"get": "areas"}), name="catalog-areas"),
    path("services/", CatalogViewSet.as_view({"get": "services"}), name="catalog-services"),
    path(
        "services/<int:pk>/",
        CatalogViewSet.as_view({"get": "service_detail"}),
        name="catalog-service",
    ),
    *crud_urls("admin/services/categories", AdminCategoryViewSet, "admin-service-category"),
    *crud_urls("admin/services", AdminServiceViewSet, "admin-service"),
    *crud_urls("admin/service-areas", AdminServiceAreaViewSet, "admin-service-area"),
    path(
        "admin/services/<int:service_id>/rates/",
        AdminServiceRateViewSet.as_view({"get": "list", "post": "create"}),
        name="admin-service-rates",
    ),
    path(
        "admin/settings/platform/",
        AdminPlatformConfigViewSet.as_view({"get": "retrieve", "patch": "partial_update"}),
        name="admin-platform-config",
    ),
]
