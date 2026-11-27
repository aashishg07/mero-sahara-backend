"""Geodata domain rules: entity invariants and per-layer filter validation.

Neither needed a database. The entities had no __post_init__ at all, and the
filter validation lived next to a dict of ORM join paths — the domain layer is
not allowed to know that "municipality__province_id" is a thing, so the
translation now sits in FederalRepo and only public keys reach the usecase.
"""

from unittest.mock import Mock

import pytest

from common.exceptions import ValidationException
from geodata.db.repository.federal_repo import FederalRepo
from geodata.domain.entity.federal_entity import (
    DistrictEntity,
    MunicipalityEntity,
    ProvinceEntity,
    WardEntity,
)
from geodata.domain.error.errors import (
    UnsupportedGeoFilterException,
    UnsupportedGeoLayerException,
)
from geodata.domain.usecase.federal_usecase import FederalUseCase


class TestEntityValidation:
    def test_province_requires_a_name(self):
        with pytest.raises(ValidationException):
            ProvinceEntity(id=1, name="   ")

    def test_province_requires_positive_id(self):
        with pytest.raises(ValidationException):
            ProvinceEntity(id=0, name="Bagmati")

    def test_district_requires_its_parent(self):
        with pytest.raises(ValidationException):
            DistrictEntity(id=1, name="Kathmandu", province_id=0)

    def test_municipality_requires_both_ancestors(self):
        with pytest.raises(ValidationException):
            MunicipalityEntity(id=1, name="Budhanilkantha", province_id=3, district_id=None)

    def test_ward_validates_its_number_not_a_name(self):
        with pytest.raises(ValidationException):
            WardEntity(id=1, ward_number=0, municipality_id=5)

    def test_valid_entities_construct(self):
        assert ProvinceEntity(id=3, name="Bagmati").name == "Bagmati"
        assert DistrictEntity(id=27, name="Kathmandu", province_id=3).province_id == 3
        assert WardEntity(id=9, ward_number=12, municipality_id=5).ward_number == 12


class TestLayerFilterValidation:
    def _usecase(self):
        return FederalUseCase(Mock())

    def test_unknown_layer_rejected(self):
        with pytest.raises(UnsupportedGeoLayerException):
            self._usecase()._get_mapped_filters("continent", {})

    def test_filter_valid_for_another_layer_is_rejected(self):
        """`ward_number` is meaningful on ward and nowhere else."""
        with pytest.raises(UnsupportedGeoFilterException):
            self._usecase()._get_mapped_filters("province", {"ward_number": 4})

    def test_valid_filters_pass_through_as_public_keys(self):
        result = self._usecase()._get_mapped_filters("ward", {"province_id": 3, "ward_number": 4})
        assert result == {"province_id": 3, "ward_number": 4}

    def test_no_orm_paths_leak_into_the_domain(self):
        """The domain must not contain Django join syntax."""
        for keys in FederalUseCase.LAYER_FILTERS.values():
            assert not any("__" in key for key in keys)

    def test_repo_covers_every_key_the_domain_admits(self):
        """The two halves of the split must stay in step: anything the usecase
        lets through has to have a column mapping, or it would be dropped."""
        for layer, keys in FederalUseCase.LAYER_FILTERS.items():
            assert set(keys) == set(FederalRepo.LAYER_FILTER_COLUMNS[layer])
