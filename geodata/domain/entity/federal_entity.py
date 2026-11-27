"""
Domain entities for federal administrative boundaries.
Pure Python dataclasses — no framework dependencies.
"""

from dataclasses import dataclass

from common.exceptions import ValidationException


def _require_positive_id(value: int, field: str) -> None:
    if value is None or int(value) <= 0:
        raise ValidationException(f"{field} must be a positive integer")


def _require_name(value: str) -> None:
    if not value or not str(value).strip():
        raise ValidationException("name is required")


@dataclass
class ProvinceEntity:
    """Domain entity representing a province."""

    id: int
    name: str
    name_ne: str = None  # Nepali name
    cbs_code: int = None  # Central Bureau of Statistics code
    boundary: str = None  # WKT geometry string (only in detail views)

    def __post_init__(self):
        _require_positive_id(self.id, "id")
        _require_name(self.name)


@dataclass
class DistrictEntity:
    """Domain entity representing a district."""

    id: int
    name: str
    province_id: int
    name_ne: str = None
    cbs_code: int = None
    boundary: str = None

    def __post_init__(self):
        _require_positive_id(self.id, "id")
        _require_positive_id(self.province_id, "province_id")
        _require_name(self.name)


@dataclass
class MunicipalityEntity:
    """Domain entity representing a municipality."""

    id: int
    name: str
    province_id: int
    district_id: int
    name_ne: str = None
    cbs_code: int = None
    boundary: str = None

    def __post_init__(self):
        _require_positive_id(self.id, "id")
        _require_positive_id(self.province_id, "province_id")
        _require_positive_id(self.district_id, "district_id")
        _require_name(self.name)


@dataclass
class WardEntity:
    """Domain entity representing a ward."""

    id: int
    ward_number: int
    municipality_id: int
    boundary: str = None

    def __post_init__(self):
        _require_positive_id(self.id, "id")
        _require_positive_id(self.municipality_id, "municipality_id")
        # A ward has no name — its number is the identity.
        _require_positive_id(self.ward_number, "ward_number")
