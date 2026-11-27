"""
Django ORM implementation of federal geodata repositories.
Infrastructure layer — framework-specific code lives here.
"""

from django.contrib.gis.db.models.functions import Centroid
from django.db.models import CharField, Value
from django.db.models.functions import Cast, Concat

from common.utils import DEFAULT_PAGE_SIZE, Paginator
from common.utils.lookup import lookup_page
from geodata.domain.entity.federal_entity import (
    DistrictEntity,
    MunicipalityEntity,
    ProvinceEntity,
    WardEntity,
)
from geodata.domain.ports.federal_port import FederalRepositoryPort
from geodata.models import District, Municipality, Province, Ward


class FederalRepo(FederalRepositoryPort):
    """
    Django ORM data access for federal administrative boundaries.

    All list methods return .values() QuerySets (no full model hydration)
    for performance. Detail methods return domain entities.
    """

    # Maps layer name strings to their Django model classes.
    # Used by get_queryset_for_layer for dynamic tile/GeoJSON queries.
    VECTOR_TILE_MODELS = {
        "province": Province,
        "district": District,
        "municipality": Municipality,
        "ward": Ward,
    }

    # Public filter key -> ORM lookup, per layer. This lives here and not in the
    # usecase because "municipality__province_id" is a Django join path, and the
    # domain layer must not encode ORM field names. FederalUseCase.LAYER_FILTERS
    # owns the same key sets on the public side and rejects unknown ones before
    # a query is ever built; this map only translates what already passed.
    LAYER_FILTER_COLUMNS = {
        "province": {
            "province_id": "id",
        },
        "district": {
            "province_id": "province_id",
            "district_id": "id",
        },
        "municipality": {
            "province_id": "province_id",
            "district_id": "district_id",
            "municipality_id": "id",
        },
        "ward": {
            "province_id": "municipality__province_id",
            "district_id": "municipality__district_id",
            "municipality_id": "municipality_id",
            "ward_id": "id",
            "ward_number": "ward_number",
        },
    }

    # Provinces
    def list_provinces(self, page: int = 1, page_size: int = DEFAULT_PAGE_SIZE) -> dict:
        """Paginated provinces (id, name, name_ne, cbs_code).

        Province is the one federal model with Meta.ordering, but the order_by
        is stated here anyway: pagination depends on it, and relying on a Meta
        default that a fork might change is how pages start repeating rows.
        """
        queryset = Province.objects.order_by("name", "id").values(
            "id", "name", "name_ne", "cbs_code"
        )
        return Paginator.paginate_queryset(queryset, page, page_size)

    def get_province_by_id(self, pk: int):
        """
        Return ProvinceEntity by primary key, or None if not found.

        Args:
            pk: Province primary key
        """
        try:
            p = Province.objects.get(id=pk)
            return ProvinceEntity(
                id=p.id,
                name=p.name,
                name_ne=p.name_ne,
                cbs_code=p.cbs_code,
                boundary=str(p.boundary) if p.boundary else None,
            )
        except Province.DoesNotExist:
            return None

    # Districts
    def list_districts(
        self,
        province_cbs_code: int | None = None,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> dict:
        """
        Return districts as values QuerySet (id, name, name_ne, cbs_code).

        Args:
            province_cbs_code: Optional CBS code to filter by province
        """
        queryset = District.objects.order_by("name", "id").values(
            "id", "name", "name_ne", "cbs_code"
        )
        if province_cbs_code:
            queryset = queryset.filter(province__cbs_code=province_cbs_code)
        return Paginator.paginate_queryset(queryset, page, page_size)

    def get_district_by_cbs_code(self, cbs_code: int):
        """
        Return DistrictEntity by CBS code, or None if not found.

        Args:
            cbs_code: District CBS (Central Bureau of Statistics) code
        """
        try:
            d = District.objects.get(cbs_code=cbs_code)
            return DistrictEntity(
                id=d.id,
                name=d.name,
                name_ne=d.name_ne,
                cbs_code=d.cbs_code,
                province_id=d.province_id,
                boundary=str(d.boundary) if d.boundary else None,
            )
        except District.DoesNotExist:
            return None

    # Municipalities
    def list_municipalities(
        self,
        district_cbs_code: int | None = None,
        province_cbs_code: int | None = None,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> dict:
        """
        Return municipalities as values QuerySet (id, name, name_ne, cbs_code).

        Args:
            district_cbs_code: Optional CBS code to filter by district
            province_cbs_code: Optional CBS code to filter by province
        """
        queryset = Municipality.objects.order_by("name", "id").values(
            "id", "name", "name_ne", "cbs_code"
        )
        if district_cbs_code:
            queryset = queryset.filter(district__cbs_code=district_cbs_code)
        if province_cbs_code:
            queryset = queryset.filter(province__cbs_code=province_cbs_code)
        return Paginator.paginate_queryset(queryset, page, page_size)

    def get_municipality_by_cbs_code(self, cbs_code: int):
        """
        Return MunicipalityEntity by CBS code, or None if not found.

        Args:
            cbs_code: Municipality CBS code
        """
        try:
            m = Municipality.objects.get(cbs_code=cbs_code)
            return MunicipalityEntity(
                id=m.id,
                name=m.name,
                name_ne=m.name_ne,
                cbs_code=m.cbs_code,
                province_id=m.province_id,
                district_id=m.district_id,
                boundary=str(m.boundary) if m.boundary else None,
            )
        except Municipality.DoesNotExist:
            return None

    # Wards
    def list_wards(
        self,
        municipality_cbs_code: int | None = None,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> dict:
        """
        Return wards as values QuerySet (id, ward_number).

        Args:
            municipality_cbs_code: Optional CBS code to filter by municipality
        """
        queryset = Ward.objects.order_by("municipality_id", "ward_number").values(
            "id", "ward_number"
        )
        if municipality_cbs_code:
            queryset = queryset.filter(municipality__cbs_code=municipality_cbs_code)
        return Paginator.paginate_queryset(queryset, page, page_size)

    def get_ward_by_id(self, pk: int):
        """
        Return WardEntity by primary key, or None if not found.

        Args:
            pk: Ward primary key
        """
        try:
            w = Ward.objects.get(id=pk)
            return WardEntity(
                id=w.id,
                ward_number=w.ward_number,
                municipality_id=w.municipality_id,
                boundary=str(w.boundary) if w.boundary else None,
            )
        except Ward.DoesNotExist:
            return None

    # Which model + label each lookup layer uses. Ward is the odd one: it has no
    # name column at all, so its label is derived from ward_number.
    def lookup_provinces(
        self, search: str | None = None, page: int = 1, page_size: int = 10
    ) -> dict:
        """Lean {id, label} page of provinces."""
        return lookup_page(
            Province.objects.all(),
            label="name",
            page=page,
            page_size=page_size,
            search=search,
            search_fields=("name", "name_ne"),
        )

    def lookup_districts(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
        province_cbs_code: int | None = None,
    ) -> dict:
        """Lean {id, label} page of districts, optionally within one province."""
        queryset = District.objects.all()
        if province_cbs_code:
            queryset = queryset.filter(province__cbs_code=province_cbs_code)
        return lookup_page(
            queryset,
            label="name",
            page=page,
            page_size=page_size,
            search=search,
            search_fields=("name", "name_ne"),
        )

    def lookup_municipalities(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
        district_cbs_code: int | None = None,
        province_cbs_code: int | None = None,
    ) -> dict:
        """Lean {id, label} page of municipalities, optionally narrowed."""
        queryset = Municipality.objects.all()
        if district_cbs_code:
            queryset = queryset.filter(district__cbs_code=district_cbs_code)
        elif province_cbs_code:
            queryset = queryset.filter(province__cbs_code=province_cbs_code)
        return lookup_page(
            queryset,
            label="name",
            page=page,
            page_size=page_size,
            search=search,
            search_fields=("name", "name_ne"),
        )

    def lookup_wards(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
        municipality_cbs_code: int | None = None,
    ) -> dict:
        """Lean {id, label} page of wards, optionally within one municipality.

        Ward has no name column, so the label is built from its number. Search
        is left unset: "Ward 12" is not something a user types to find a ward —
        they pick a municipality first and read the short numbered list.
        """
        queryset = Ward.objects.all()
        if municipality_cbs_code:
            queryset = queryset.filter(municipality__cbs_code=municipality_cbs_code)
        return lookup_page(
            queryset,
            label=Concat(Value("Ward "), Cast("ward_number", CharField())),
            page=page,
            page_size=page_size,
        )

    def get_queryset_for_layer(self, layer: str, filters: dict | None = None):
        """
        Return a filtered QuerySet for a geospatial layer.

        Used by vector tile and GeoJSON views to get geometry data.

        Args:
            layer: Layer name (province/district/municipality/ward)
            filters: Public filter keys, already validated by the usecase

        Returns:
            Filtered QuerySet, or None if layer is unknown
        """
        model_class = self.VECTOR_TILE_MODELS.get(layer)
        if not model_class:
            return None
        columns = self.LAYER_FILTER_COLUMNS.get(layer, {})
        # Unknown keys were rejected upstream; ignoring any that slip through
        # keeps an unmapped key from becoming an arbitrary ORM lookup.
        orm_filters = {
            columns[key]: value for key, value in (filters or {}).items() if key in columns
        }
        qs = model_class.objects.all()
        if orm_filters:
            qs = qs.filter(**orm_filters)
        return qs

    def get_province_centroid(self):
        """
        Return provinces annotated with centroid geometry.

        Used by the ProvinceCentroidGeoJSONViewSet to serve centroid GeoJSON.
        """
        return Province.objects.annotate(centroid=Centroid("boundary")).values(
            "id", "name", "name_ne", "code", "cbs_code", "bbox", "centroid"
        )
