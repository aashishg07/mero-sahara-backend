"""SiteInfo domain errors.

There is deliberately no SiteInfoNotFoundException. SiteInfo is a singleton
whose loader self-heals with get_or_create and whose delete() is blocked, so
"not found" is not a reachable state — a class for it would never be raised.
"""

from common.exceptions import ValidationException


class InvalidBrandingColorException(ValidationException):
    message = "Color must be a #rrggbb hex value"
