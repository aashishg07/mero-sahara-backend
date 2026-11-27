"""
Federal Geodata Use Cases - Pure Business Logic.
NO framework dependencies allowed here.
"""

from geodata.domain.error.errors import (
    UnsupportedGeoFilterException,
    UnsupportedGeoLayerException,
)
from geodata.domain.ports.federal_port import FederalRepositoryPort


class FederalUseCase:
    """
    Business logic for federal administrative boundary operations.

    Handles provinces, districts, municipalities, and wards.
    Provides filter mapping for vector tile and GeoJSON layer queries.
    """

    # Which public filter keys each layer accepts. Public names only — the
    # translation to ORM paths ("municipality__province_id" and friends) belongs
    # to FederalRepo, since a double-underscore join path is a Django detail and
    # the domain layer is not allowed to know about the ORM.
    LAYER_FILTERS = {
        "province": frozenset({"province_id"}),
        "district": frozenset({"province_id", "district_id"}),
        "municipality": frozenset({"province_id", "district_id", "municipality_id"}),
        "ward": frozenset(
            {"province_id", "district_id", "municipality_id", "ward_id", "ward_number"}
        ),
    }

    def __init__(self, repository: FederalRepositoryPort):
        """Repository is injected — see rules/architecture.md (constructor DI)."""
        self.repo = repository

    def get_provinces(self, page: int = 1, page_size: int = 10) -> dict:
        """Paginated provinces (id, name, name_ne, cbs_code)."""
        return self.repo.list_provinces(page=page, page_size=page_size)

    def get_province(self, pk: int):
        """Return single province by ID, or None if not found."""
        return self.repo.get_province_by_id(pk)

    def get_districts(
        self, province_cbs_code: int | None = None, page: int = 1, page_size: int = 10
    ) -> dict:
        """Paginated districts, optionally filtered by province CBS code."""
        return self.repo.list_districts(
            province_cbs_code=province_cbs_code, page=page, page_size=page_size
        )

    def get_district(self, cbs_code: int):
        """Return single district by CBS code, or None if not found."""
        return self.repo.get_district_by_cbs_code(cbs_code)

    def get_municipalities(
        self,
        district_cbs_code: int | None = None,
        province_cbs_code: int | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict:
        """Paginated municipalities, optionally filtered by district or province."""
        return self.repo.list_municipalities(
            district_cbs_code=district_cbs_code,
            province_cbs_code=province_cbs_code,
            page=page,
            page_size=page_size,
        )

    def get_municipality(self, cbs_code: int):
        """Return single municipality by CBS code, or None if not found."""
        return self.repo.get_municipality_by_cbs_code(cbs_code)

    def get_wards(
        self, municipality_cbs_code: int | None = None, page: int = 1, page_size: int = 10
    ) -> dict:
        """Paginated wards, optionally filtered by municipality CBS code."""
        return self.repo.list_wards(
            municipality_cbs_code=municipality_cbs_code, page=page, page_size=page_size
        )

    def get_ward(self, pk: int):
        """Return single ward by ID, or None if not found."""
        return self.repo.get_ward_by_id(pk)

    def get_layer_queryset(self, layer: str, filters: dict | None = None):
        """
        Return filtered queryset for a geospatial layer (used by tile/GeoJSON views).

        Args:
            layer: One of 'province', 'district', 'municipality', 'ward'
            filters: Dict of public API filter keys and values

        Returns:
            Filtered QuerySet for the requested layer

        Raises:
            UnsupportedGeoLayerException / UnsupportedGeoFilterException: unsupported layer or filter key
        """
        mapped_filters = self._get_mapped_filters(layer, filters)
        return self.repo.get_queryset_for_layer(layer=layer, filters=mapped_filters)

    # Picker feeds. Cascading by design: a client narrows districts by province,
    # municipalities by district, wards by municipality — the same CBS-code
    # filters the full lists already accept.
    def lookup_provinces(self, search=None, page=1, page_size=10) -> dict:
        """Lean {id, label} page of provinces."""
        return self.repo.lookup_provinces(search=search, page=page, page_size=page_size)

    def lookup_districts(self, search=None, page=1, page_size=10, province_cbs_code=None) -> dict:
        """Lean {id, label} page of districts."""
        return self.repo.lookup_districts(
            search=search, page=page, page_size=page_size, province_cbs_code=province_cbs_code
        )

    def lookup_municipalities(
        self, search=None, page=1, page_size=10, district_cbs_code=None, province_cbs_code=None
    ) -> dict:
        """Lean {id, label} page of municipalities."""
        return self.repo.lookup_municipalities(
            search=search,
            page=page,
            page_size=page_size,
            district_cbs_code=district_cbs_code,
            province_cbs_code=province_cbs_code,
        )

    def lookup_wards(self, search=None, page=1, page_size=10, municipality_cbs_code=None) -> dict:
        """Lean {id, label} page of wards."""
        return self.repo.lookup_wards(
            search=search,
            page=page,
            page_size=page_size,
            municipality_cbs_code=municipality_cbs_code,
        )

    def get_province_centroid(self):
        """Return provinces annotated with centroid geometry."""
        return self.repo.get_province_centroid()

    def _get_mapped_filters(self, layer: str, filters: dict | None = None) -> dict:
        """
        Validate that every filter key is meaningful for the requested layer.

        Args:
            layer: Geospatial layer name
            filters: Public filter key-value pairs

        Returns:
            The public filter keys, unchanged. FederalRepo maps them to columns.

        Raises:
            UnsupportedGeoLayerException: layer is unsupported
            UnsupportedGeoFilterException: filter key is invalid for the layer
        """
        if layer not in self.LAYER_FILTERS:
            raise UnsupportedGeoLayerException(
                f"Unsupported layer: '{layer}'. Must be one of {list(self.LAYER_FILTERS)}"
            )

        allowed = self.LAYER_FILTERS[layer]
        for public_key in filters or {}:
            if public_key not in allowed:
                raise UnsupportedGeoFilterException(
                    f"Filter '{public_key}' is not supported for the '{layer}' layer."
                )

        return dict(filters or {})
