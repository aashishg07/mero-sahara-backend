from django.contrib.gis.geos import Polygon
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from geodata.models import District, Province


class GeodataAPITests(APITestCase):
    def setUp(self):
        # Create a sample province with boundary
        self.boundary = Polygon(((0, 0), (0, 1), (1, 1), (1, 0), (0, 0)))
        self.province = Province.objects.create(
            name="Bagmati", name_ne="बाग्मती", code=3, cbs_code=3, boundary=self.boundary
        )
        self.district = District.objects.create(
            name="Kathmandu", province=self.province, boundary=self.boundary
        )

        self.province_list_url = reverse("province-list")
        self.district_list_url = reverse("district-list")
        self.province_centroid_url = reverse("province-centroid-list")

    def test_province_list(self):
        """Test listing provinces"""
        response = self.client.get(self.province_list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # Paginated like every other list endpoint.
        results = response.data["results"]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Bagmati")

    def test_district_filter_by_province(self):
        """Test filtering districts by province query param"""
        other_province = Province.objects.create(name="Gandaki", code=4, cbs_code=4)
        District.objects.create(name="Kaski", province=other_province)

        # The 'province' query param is the province CBS code (see
        # DistrictViewSet swagger docs), not the primary key.
        response = self.client.get(self.district_list_url, {"province": self.province.cbs_code})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = response.data["results"]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Kathmandu")

    def test_province_centroid_geojson(self):
        """Test GeoJSON response for province centroids"""
        response = self.client.get(self.province_centroid_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # Check GeoJSON structure
        self.assertEqual(response.data["type"], "FeatureCollection")
        self.assertTrue(len(response.data["features"]) >= 1)
        feature = response.data["features"][0]
        self.assertEqual(feature["geometry"]["type"], "Point")
        self.assertEqual(feature["properties"]["name"], "Bagmati")

    def test_invalid_province_detail(self):
        """Test retrieving non-existent province (Edge Case)"""
        url = reverse("province-detail", kwargs={"pk": 9999})
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_vector_tile_unsupported_layer(self):
        """Test vector tile with invalid layer (Edge Case)"""
        url = reverse("vector-tile", kwargs={"layer": "invalid_layer", "z": 1, "x": 1, "y": 1})
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
