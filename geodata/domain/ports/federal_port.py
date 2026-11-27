"""
Repository interface for federal administrative boundaries.

Defines the contract FederalUseCase depends on, so the domain layer never
imports the db layer. Implemented by geodata.db.repository.federal_repo.FederalRepo.
"""

from abc import ABC, abstractmethod
from typing import Any

from geodata.domain.entity.federal_entity import (
    DistrictEntity,
    MunicipalityEntity,
    ProvinceEntity,
    WardEntity,
)


class FederalRepositoryPort(ABC):
    """Persistence operations for provinces, districts, municipalities, wards."""

    @abstractmethod
    def lookup_provinces(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict:
        """Lean {id, label} page of provinces."""
        pass

    @abstractmethod
    def lookup_districts(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
        province_cbs_code: int | None = None,
    ) -> dict:
        """Lean {id, label} page of districts, optionally within one province."""
        pass

    @abstractmethod
    def lookup_municipalities(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
        district_cbs_code: int | None = None,
        province_cbs_code: int | None = None,
    ) -> dict:
        """Lean {id, label} page of municipalities, optionally narrowed."""
        pass

    @abstractmethod
    def lookup_wards(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
        municipality_cbs_code: int | None = None,
    ) -> dict:
        """Lean {id, label} page of wards, optionally within one municipality."""
        pass

    @abstractmethod
    def list_provinces(self, page: int = 1, page_size: int = 10) -> dict:
        """Return all provinces."""

    @abstractmethod
    def get_province_by_id(self, pk: int) -> ProvinceEntity | None:
        """Return one province by primary key, or None."""

    @abstractmethod
    def list_districts(
        self,
        province_cbs_code: int | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict:
        """Return districts, optionally filtered by province CBS code."""

    @abstractmethod
    def get_district_by_cbs_code(self, cbs_code: int) -> DistrictEntity | None:
        """Return one district by CBS code, or None."""

    @abstractmethod
    def list_municipalities(
        self,
        district_cbs_code: int | None = None,
        province_cbs_code: int | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict:
        """Return municipalities, optionally filtered by district or province."""

    @abstractmethod
    def get_municipality_by_cbs_code(self, cbs_code: int) -> MunicipalityEntity | None:
        """Return one municipality by CBS code, or None."""

    @abstractmethod
    def list_wards(
        self,
        municipality_cbs_code: int | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict:
        """Return wards, optionally filtered by municipality CBS code."""

    @abstractmethod
    def get_ward_by_id(self, pk: int) -> WardEntity | None:
        """Return one ward by primary key, or None."""

    @abstractmethod
    def get_queryset_for_layer(self, layer: str, filters: dict | None = None) -> Any:
        """
        Return a queryset for a geospatial layer.

        Returns a queryset rather than entities because the GeoJSON and MVT
        helpers serialize at the DB level (ST_AsMVT / ST_AsGeoJSON).
        """

    @abstractmethod
    def get_province_centroid(self) -> Any:
        """Return provinces annotated with centroid geometry."""
