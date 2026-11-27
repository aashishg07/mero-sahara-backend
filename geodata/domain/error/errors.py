from common.exceptions import ValidationException


class UnsupportedGeoLayerException(ValidationException):
    """Requested layer is not one of the federal layers this module serves."""

    message = "Unsupported geospatial layer"


class UnsupportedGeoFilterException(ValidationException):
    """Filter key is not valid for the requested layer.

    Per-layer rather than global: `district` is a legal filter on
    municipality, but meaningless on province.
    """

    message = "Filter is not supported for this layer"
