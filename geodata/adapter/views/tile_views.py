import logging
from urllib.parse import urlencode

from django.conf import settings
from django.core.cache import cache
from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema
from rest_framework import viewsets
from rest_framework.permissions import AllowAny
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response

from common.exceptions import ValidationException
from common.tile.tile import BinaryRenderer, get_mvt_from_queryset
from common.utils.responses import APIResponse
from geodata.db.repository.federal_repo import FederalRepo
from geodata.domain.usecase.federal_usecase import FederalUseCase

logger = logging.getLogger(__name__)


class FederalVectorTileViewSet(viewsets.ViewSet):
    permission_classes = [AllowAny]
    renderer_classes = (BinaryRenderer,)
    CACHE_KEY_PREFIX = "geodata:mvt"

    # Define fields that are allowed to be passed as integers
    INTEGER_FILTERS = {
        "province_id",
        "district_id",
        "municipality_id",
        "ward_id",
        "ward_number",
        "limit",
        "offset",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usecase = FederalUseCase(FederalRepo())

    def _get_cache_timeout(self):
        # getattr, not settings.X directly: a fork may delete the setting along
        # with geodata/. Keep the fallback equal to the shipped default.
        return getattr(settings, "GEODATA_VECTOR_TILE_CACHE_TIMEOUT", 1800)

    def _get_cached_tile(self, key):
        try:
            return cache.get(key)
        except Exception:
            logger.warning("Cache retrieval failed for key: %s", key, exc_info=True)
            return None

    def _set_cached_tile(self, key, value):
        try:
            cache.set(key, value, timeout=self._get_cache_timeout())
        except Exception:
            logger.warning("Cache storage failed for key: %s", key, exc_info=True)

    def _build_tile_response(self, payload):
        if not payload:
            return APIResponse.no_content()

        return Response(
            payload,
            content_type="application/vnd.mapbox-vector-tile",
            status=200,
        )

    def finalize_response(self, request, response, *args, **kwargs):
        """
        Render errors as JSON, tile payloads as binary.

        renderer_classes is BinaryRenderer only, and BinaryRenderer.render
        returns whatever it is given untouched — correct for MVT bytes, wrong
        for an error body. An error dict handed to HttpResponse is iterated, so
        `{"message": ..., "code": ...}` was served as the literal 11 bytes
        `messagecode` under Content-Type application/octet-stream. Every 4xx/5xx
        on this route was unreadable.

        Swapping the renderer for non-2xx responses gives the same
        {"message", "code"} JSON body as every other endpoint in the project,
        and leaves the 200/204 tile path exactly as it was.

        Set on the *request*, not the response: DRF's own finalize_response
        copies request.accepted_renderer onto the response, so anything set
        here on the response directly is overwritten by the super() call.
        """
        if response.status_code >= 400:
            request.accepted_renderer = JSONRenderer()
            request.accepted_media_type = "application/json"
        return super().finalize_response(request, response, *args, **kwargs)

    def _validate_and_parse_params(self, params):
        # ValidationException (domain), not DRF's ValidationError: DRF's is
        # rendered by its own handler as a bare field->messages mapping with no
        # `message` key, which is off-contract for this API (.claude/rules/api.md).
        validated = {}
        for key, value in params.items():
            if key not in self.INTEGER_FILTERS:
                raise ValidationException(f"Unsupported parameter: {key}")

            try:
                val = int(value)
                if val < 0 or (key not in {"limit", "offset"} and val < 1):
                    raise ValueError()
                validated[key] = val
            except (ValueError, TypeError):
                raise ValidationException(f"{key} must be a valid positive integer")
        return validated

    def _get_cache_key(self, layer, z, x, y, filters):
        query_string = urlencode(sorted(filters.items()))
        return f"{self.CACHE_KEY_PREFIX}:{layer}:{z}:{x}:{y}:{query_string}"

    @swagger_auto_schema(
        operation_description="Return vector-tile boundaries for the requested geodata layer.",
        manual_parameters=[
            openapi.Parameter(
                "layer",
                openapi.IN_PATH,
                type=openapi.TYPE_STRING,
                required=True,
                enum=["province", "district", "municipality", "ward"],
            ),
            openapi.Parameter("z", openapi.IN_PATH, type=openapi.TYPE_INTEGER, required=True),
            openapi.Parameter("x", openapi.IN_PATH, type=openapi.TYPE_INTEGER, required=True),
            openapi.Parameter("y", openapi.IN_PATH, type=openapi.TYPE_INTEGER, required=True),
            openapi.Parameter("province_id", openapi.IN_QUERY, type=openapi.TYPE_INTEGER),
            openapi.Parameter("district_id", openapi.IN_QUERY, type=openapi.TYPE_INTEGER),
            openapi.Parameter("municipality_id", openapi.IN_QUERY, type=openapi.TYPE_INTEGER),
            openapi.Parameter("ward_id", openapi.IN_QUERY, type=openapi.TYPE_INTEGER),
            openapi.Parameter("ward_number", openapi.IN_QUERY, type=openapi.TYPE_INTEGER),
            openapi.Parameter("limit", openapi.IN_QUERY, type=openapi.TYPE_INTEGER),
            openapi.Parameter("offset", openapi.IN_QUERY, type=openapi.TYPE_INTEGER),
        ],
        responses={200: "Binary MVT payload", 204: "No Content", 400: "Bad Request"},
    )
    def vector_tile(self, request, layer=None, z=None, x=None, y=None):
        # Validation
        params = self._validate_and_parse_params(request.query_params)
        limit = params.pop("limit", -1)
        offset = params.pop("offset", 0)

        # Caching logic
        cache_key = self._get_cache_key(
            layer, z, x, y, {**params, "limit": limit, "offset": offset}
        )
        payload = self._get_cached_tile(cache_key)

        if payload is not None:
            return self._build_tile_response(payload)

        # Generation. An unsupported layer or filter key raises
        # ValidationException from the usecase, which custom_exception_handler
        # already renders as a 400 — no local translation needed.
        queryset = self.usecase.get_layer_queryset(layer=layer, filters=params)
        mvt = get_mvt_from_queryset(queryset=queryset, z=z, x=x, y=y, limit=limit, offset=offset)

        # Cache and Response
        self._set_cached_tile(cache_key, bytes(mvt))
        return self._build_tile_response(mvt)
