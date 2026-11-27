import re
from dataclasses import dataclass, field

from common.exceptions import ValidationException
from siteinfo.domain.error.errors import InvalidBrandingColorException

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


@dataclass
class SiteInfoEntity:
    app_name: str
    org_name: str
    app_logo_url: str = ""
    primary_color: str = "#0b1e51"
    button_color: str = "#003266"
    allow_self_signup: bool = True
    # Freeform scalar settings (see SiteInfo.extra) and key->url asset map
    # (see SiteInfoAsset) — both read-only from the API's perspective via
    # this entity; writes go through UpdateSiteInfoEntity.extra (scalars) or
    # the dedicated upload_logo/upsert_asset usecase methods (files).
    extra: dict = field(default_factory=dict)
    assets: dict = field(default_factory=dict)
    # Which scope_type values a UserRole assignment / a scope-gated endpoint
    # can name — the keys of settings.RBAC_SCOPE_MODELS, "global" excluded
    # (every deployment has that one implicitly; this list is only the
    # optional, project-specific ones). Read-only and computed fresh from
    # settings on every request — never stored, never patchable, same
    # reasoning as the old rbac_scope_mode field this replaces: it names an
    # authorization-relevant fact the frontend needs to discover, not a
    # runtime-editable setting.
    scope_types: list[str] = field(default_factory=list)

    def __post_init__(self):
        if not self.app_name or not self.app_name.strip():
            raise ValidationException("app_name is required")
        if not self.org_name or not self.org_name.strip():
            raise ValidationException("org_name is required")
        if not _HEX_COLOR_RE.match(self.primary_color):
            raise InvalidBrandingColorException("primary_color must be a #rrggbb hex color")
        if not _HEX_COLOR_RE.match(self.button_color):
            raise InvalidBrandingColorException("button_color must be a #rrggbb hex color")


@dataclass
class UpdateSiteInfoEntity:
    """
    Partial-update payload — every field optional, NO validation here (same
    split as document.domain.entity.UpdateDocumentDataEntity /
    user.domain.entity.user_entity.UpdateUserProfileEntity). A field left as
    None means "not supplied"; the repository skips it rather than writing
    NULL over the existing value.

    Deliberately no __post_init__: rest_framework_dataclasses constructs this
    entity directly during to_internal_value() on a *partial* serializer,
    before it has stripped its own missing-field sentinel back to None —
    validation here would run against that sentinel, not a real value or
    None. Hex-color validation instead lives on UpdateSiteInfoSerializer
    (validate_primary_color/validate_button_color), which only ever sees
    fields the client actually supplied.

    No app_logo_url here — the logo is a real file now, uploaded via
    POST /site-info/logo/ (multipart), not a string in this JSON PATCH body.
    """

    app_name: str | None = None
    org_name: str | None = None
    primary_color: str | None = None
    button_color: str | None = None
    allow_self_signup: bool | None = None
    # None = "not supplied" (repo skips it); {} is a real, deliberate value —
    # "replace extra with an empty dict" — and must NOT be treated as absent.
    # SiteInfoRepository.update()'s `if value is not None` already gets this
    # right for every field including this one.
    extra: dict | None = None
