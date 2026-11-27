"""MunicipalityViewSet and WardViewSet had no tests.

The federal endpoints are public reads, so what matters is the filter contract:
every child list filters by its *parent's CBS code*, not a primary key, and
ward filters by municipality. Getting that wrong silently returns the wrong
rows rather than erroring.
"""

import pytest
from django.contrib.gis.geos import Polygon
from django.urls import reverse

from geodata.models import District, Municipality, Province, Ward


@pytest.fixture
def boundary():
    return Polygon(((0, 0), (0, 1), (1, 1), (1, 0), (0, 0)))


@pytest.fixture
def hierarchy(db, boundary):
    province = Province.objects.create(name="Bagmati", code=3, cbs_code=3, boundary=boundary)
    other_province = Province.objects.create(name="Gandaki", code=4, cbs_code=4)
    district = District.objects.create(
        name="Kathmandu", province=province, cbs_code=27, boundary=boundary
    )
    other_district = District.objects.create(name="Kaski", province=other_province, cbs_code=40)
    municipality = Municipality.objects.create(
        name="Budhanilkantha",
        province=province,
        district=district,
        cbs_code=2701,
        boundary=boundary,
    )
    other_municipality = Municipality.objects.create(
        name="Pokhara", province=other_province, district=other_district, cbs_code=4001
    )
    ward = Ward.objects.create(ward_number=12, municipality=municipality, boundary=boundary)
    other_ward = Ward.objects.create(ward_number=3, municipality=other_municipality)
    return {
        "province": province,
        "district": district,
        "municipality": municipality,
        "other_municipality": other_municipality,
        "ward": ward,
        "other_ward": other_ward,
    }


@pytest.mark.django_db
class TestMunicipalityEndpoints:
    def test_list_returns_every_municipality(self, client, hierarchy):
        response = client.get(reverse("municipality-list"))

        assert response.status_code == 200
        assert response.data["count"] == 2

    def test_list_filters_by_district_cbs_code(self, client, hierarchy):
        """The `district` query param is a CBS code, not a pk."""
        response = client.get(
            reverse("municipality-list"), {"district": hierarchy["district"].cbs_code}
        )

        assert response.status_code == 200
        assert [row["name"] for row in response.data["results"]] == ["Budhanilkantha"]

    def test_list_filters_by_province_cbs_code(self, client, hierarchy):
        response = client.get(
            reverse("municipality-list"), {"province": hierarchy["province"].cbs_code}
        )

        assert response.status_code == 200
        assert [row["name"] for row in response.data["results"]] == ["Budhanilkantha"]

    def test_detail_looks_up_by_cbs_code_not_pk(self, client, hierarchy):
        """The URL kwarg is named `pk` but the lookup is by CBS code, as the
        swagger parameter documents. Note ward-detail is the other way round and
        really does take a primary key — the two are not consistent with each
        other, so this pins which is which.
        """
        municipality = hierarchy["municipality"]

        by_cbs = client.get(reverse("municipality-detail", kwargs={"pk": municipality.cbs_code}))

        assert by_cbs.status_code == 200
        assert by_cbs.data["name"] == "Budhanilkantha"

    def test_detail_of_missing_municipality_returns_404(self, client, hierarchy):
        response = client.get(reverse("municipality-detail", kwargs={"pk": 999999}))

        assert response.status_code == 404


@pytest.mark.django_db
class TestWardEndpoints:
    def test_list_returns_every_ward(self, client, hierarchy):
        response = client.get(reverse("ward-list"))

        assert response.status_code == 200
        assert response.data["count"] == 2

    def test_list_filters_by_municipality_cbs_code(self, client, hierarchy):
        response = client.get(
            reverse("ward-list"), {"municipality": hierarchy["municipality"].cbs_code}
        )

        assert response.status_code == 200
        assert [row["ward_number"] for row in response.data["results"]] == [12]

    def test_detail_looks_up_by_primary_key(self, client, hierarchy):
        """Unlike municipality-detail, this one is a real pk lookup."""
        response = client.get(reverse("ward-detail", kwargs={"pk": hierarchy["ward"].id}))

        assert response.status_code == 200
        assert response.data["ward_number"] == 12

    def test_detail_of_missing_ward_returns_404(self, client, hierarchy):
        response = client.get(reverse("ward-detail", kwargs={"pk": 999999}))

        assert response.status_code == 404


@pytest.mark.django_db
class TestGeodataListPagination:
    """The four federal lists used to return bare unpaginated arrays, and three
    of the four had no ORDER BY at all — only Province had Meta.ordering.

    Paginating an unordered queryset is the bug worth testing for: LIMIT/OFFSET
    with no ORDER BY lets Postgres return rows in any order, so a row can appear
    on two pages or on none.
    """

    def test_list_carries_the_standard_envelope(self, client, hierarchy):
        response = client.get(reverse("municipality-list"))

        assert response.status_code == 200
        for key in ("links", "total_pages", "count", "current_page", "page_size", "results"):
            assert key in response.data

    def test_page_size_is_honoured(self, client, hierarchy):
        response = client.get(reverse("municipality-list"), {"page_size": 1})

        assert response.data["page_size"] == 1
        assert len(response.data["results"]) == 1
        assert response.data["count"] == 2
        assert response.data["total_pages"] == 2

    def test_paging_does_not_repeat_or_drop_rows(self, client, boundary, hierarchy):
        province = hierarchy["province"]
        district = hierarchy["district"]
        for name in ["Zeta Muni", "Alpha Muni", "Mid Muni"]:
            Municipality.objects.create(
                name=name, province=province, district=district, cbs_code=abs(hash(name)) % 9000
            )

        seen = []
        for page in (1, 2, 3):
            response = client.get(reverse("municipality-list"), {"page": page, "page_size": 2})
            seen.extend(row["id"] for row in response.data["results"])

        assert len(seen) == len(set(seen)) == 5

    def test_wards_are_ordered_deterministically(self, client, hierarchy):
        """Ward has no name, so it orders by (municipality_id, ward_number)."""
        Ward.objects.create(ward_number=1, municipality=hierarchy["municipality"])

        response = client.get(
            reverse("ward-list"), {"municipality": hierarchy["municipality"].cbs_code}
        )

        numbers = [row["ward_number"] for row in response.data["results"]]
        assert numbers == sorted(numbers)
