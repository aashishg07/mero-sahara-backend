"""SiteInfoEntity validation.

Every branding field has a non-None fallback on purpose: an unset branding var
used to render the literal string "None" in live emails. These tests pin the
validation that keeps that closed, including the hex-colour rule that now
raises a named domain exception.
"""

import pytest

from common.exceptions import ValidationException
from siteinfo.domain.entity.site_info_entity import SiteInfoEntity, UpdateSiteInfoEntity
from siteinfo.domain.error.errors import InvalidBrandingColorException


def _entity(**overrides):
    defaults = {"app_name": "App", "org_name": "Org"}
    defaults.update(overrides)
    return SiteInfoEntity(**defaults)


class TestRequiredFields:
    @pytest.mark.parametrize("value", ["", "   "])
    def test_blank_app_name_is_rejected(self, value):
        with pytest.raises(ValidationException):
            _entity(app_name=value)

    @pytest.mark.parametrize("value", ["", "   "])
    def test_blank_org_name_is_rejected(self, value):
        with pytest.raises(ValidationException):
            _entity(org_name=value)


class TestColourValidation:
    @pytest.mark.parametrize(
        "value",
        ["0b1e51", "#0b1e5", "#0b1e511", "#gggggg", "", "red", "#ABC"],
    )
    def test_malformed_colours_are_rejected(self, value):
        with pytest.raises(InvalidBrandingColorException):
            _entity(primary_color=value)

    @pytest.mark.parametrize("value", ["#0b1e51", "#FFFFFF", "#AbCdEf"])
    def test_six_digit_hex_is_accepted_in_either_case(self, value):
        assert _entity(primary_color=value).primary_color == value

    def test_button_colour_is_validated_too(self):
        with pytest.raises(InvalidBrandingColorException):
            _entity(button_color="nope")

    def test_named_exception_is_still_a_validation_error(self):
        """It inherits ValidationException, so the handler renders it as a 400
        exactly as before it was given its own name."""
        with pytest.raises(ValidationException):
            _entity(button_color="nope")


class TestDefaults:
    def test_defaults_are_never_none(self):
        entity = _entity()
        assert entity.primary_color and entity.button_color
        assert entity.app_logo_url == ""
        assert entity.allow_self_signup is True

    def test_collection_defaults_are_not_shared_between_instances(self):
        """field(default_factory=dict) rather than a mutable default."""
        first, second = _entity(), _entity()
        first.extra["k"] = "v"
        assert second.extra == {}


class TestUpdateEntityIsUnvalidated:
    def test_partial_update_entity_accepts_anything(self):
        """Deliberately unvalidated — a None field means "not supplied", and the
        repository writes only what was given. Same split as
        UpdateDocumentDataEntity and UpdateUserProfileEntity.
        """
        assert UpdateSiteInfoEntity(primary_color="not-a-colour").primary_color == "not-a-colour"
