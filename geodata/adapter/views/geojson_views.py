from rest_framework import viewsets
from rest_framework.permissions import AllowAny

from common.geojson.geojson import get_geojson_response
from geodata.db.repository.federal_repo import FederalRepo
from geodata.domain.usecase.federal_usecase import FederalUseCase


class ProvinceCentroidGeoJSONViewSet(viewsets.ViewSet):
    permission_classes = [AllowAny]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usecase = FederalUseCase(FederalRepo())

    def list(self, request):
        """
        Returns provinces with their centroids in GeoJSON format.
        """
        queryset = self.usecase.get_province_centroid()
        return get_geojson_response(queryset, geo_col="centroid")
