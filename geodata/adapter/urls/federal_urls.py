"""Federal boundary routes.

The four viewsets already used `list`/`retrieve`, so a router maps them
directly and every url name is preserved (province-list, province-detail, …).
Only the paths change: province-list/ -> provinces/, province-detail/{pk}/ ->
provinces/{pk}/, and the geodata/ mount prefix is dropped so these read
/api/v1/{resource}/ like every other module.

Read-only by design — no create/update/delete anywhere in this module.

Note district-detail and municipality-detail take a **CBS code** in a kwarg
named `pk`, while province-detail and ward-detail take a real primary key. That
asymmetry predates this change and is pinned by tests; it is an API decision to
settle separately, not something to alter while moving routes.
"""

from django.urls import path
from rest_framework.routers import SimpleRouter

from geodata.adapter.views.federal_views import (
    DistrictViewSet,
    MunicipalityViewSet,
    ProvinceViewSet,
    WardViewSet,
)
from geodata.adapter.views.geojson_views import ProvinceCentroidGeoJSONViewSet
from geodata.adapter.views.tile_views import FederalVectorTileViewSet

router = SimpleRouter()
router.register(r"provinces", ProvinceViewSet, basename="province")
router.register(r"districts", DistrictViewSet, basename="district")
router.register(r"municipalities", MunicipalityViewSet, basename="municipality")
router.register(r"wards", WardViewSet, basename="ward")

urlpatterns = [
    # Kept as explicit paths: neither is a collection/detail route on one of the
    # four resources above. The tile route previously had no name= at all and so
    # could not be reversed.
    path(
        "provinces/centroids/",
        ProvinceCentroidGeoJSONViewSet.as_view({"get": "list"}),
        name="province-centroid-list",
    ),
    path(
        "vector-tiles/<str:layer>/<int:z>/<int:x>/<int:y>/",
        FederalVectorTileViewSet.as_view({"get": "vector_tile"}),
        name="vector-tile",
    ),
    *router.urls,
]
