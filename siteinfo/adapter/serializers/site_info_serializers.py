import re

from rest_framework import serializers
from rest_framework_dataclasses.serializers import DataclassSerializer

from siteinfo.domain.entity.site_info_entity import SiteInfoEntity, UpdateSiteInfoEntity

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class SiteInfoResponseSerializer(DataclassSerializer):
    """Full SiteInfo — the public GET response. Nothing sensitive in it."""

    # Declared explicitly rather than left to DataclassSerializer's
    # auto-inference from the `dict` type hint: extra can hold arbitrary
    # JSON-serializable values (JSONField, not a plain string-keyed dict),
    # while assets is always key -> URL string. read_only=True here instead
    # of via Meta.read_only_fields — rest_framework_dataclasses asserts a
    # field can't be both explicitly declared AND named in read_only_fields.
    extra = serializers.JSONField(read_only=True)
    assets = serializers.DictField(child=serializers.CharField(), read_only=True)
    scope_types = serializers.ListField(child=serializers.CharField(), read_only=True)

    class Meta:
        dataclass = SiteInfoEntity
        fields = [
            "app_name",
            "org_name",
            "app_logo_url",
            "primary_color",
            "button_color",
            "allow_self_signup",
            "extra",
            "assets",
            "scope_types",
        ]
        read_only_fields = [
            "app_name",
            "org_name",
            "app_logo_url",
            "primary_color",
            "button_color",
            "allow_self_signup",
        ]


class UpdateSiteInfoSerializer(DataclassSerializer):
    """
    PATCH request body. Bound to UpdateSiteInfoEntity, not SiteInfoEntity:
    every field is optional here, and the strict entity's __post_init__
    would reject a body that omits e.g. app_name.

    No app_logo_url here — logo uploads go through POST /site-info/logo/
    (multipart), not this JSON body.
    """

    extra = serializers.JSONField(required=False)

    class Meta:
        dataclass = UpdateSiteInfoEntity
        fields = [
            "app_name",
            "org_name",
            "primary_color",
            "button_color",
            "allow_self_signup",
            "extra",
        ]

    def validate_primary_color(self, value):
        if not _HEX_COLOR_RE.match(value):
            raise serializers.ValidationError("Must be a #rrggbb hex color")
        return value

    def validate_button_color(self, value):
        if not _HEX_COLOR_RE.match(value):
            raise serializers.ValidationError("Must be a #rrggbb hex color")
        return value
