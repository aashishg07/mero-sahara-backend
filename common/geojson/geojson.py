import json

from django.contrib.gis.geos import GEOSGeometry
from django.core.serializers import serialize
from rest_framework import status
from rest_framework.response import Response


def get_geojson_from_queryset(queryset, geo_col="boundary"):
    """
    Returns a GeoJSON dictionary from a queryset.
    Supports both model instances (via Django serializer) and dictionaries (manual).
    """
    if not queryset:
        return {"type": "FeatureCollection", "features": []}

    # Check if we have a ValuesQuerySet (list of dictionaries)
    if isinstance(queryset[0], dict):
        features = []
        for row in queryset:
            geom = row.pop(geo_col, None)

            # Convert geometry to GeoJSON-compatible dict
            if isinstance(geom, GEOSGeometry):
                geometry = json.loads(geom.geojson)
            elif isinstance(geom, str):
                try:
                    geometry = json.loads(geom)
                except json.JSONDecodeError:
                    geometry = None
            else:
                geometry = geom

            features.append({"type": "Feature", "geometry": geometry, "properties": row})

        return {"type": "FeatureCollection", "features": features}

    # Fallback to Django's built-in serializer for model querysets
    geojson_str = serialize(
        "geojson",
        queryset,
        geometry_field=geo_col,
    )
    return json.loads(geojson_str)


def get_geojson_response(queryset, geo_col="boundary"):
    """
    Returns a DRF Response object containing the GeoJSON FeatureCollection.
    """
    geojson = get_geojson_from_queryset(queryset, geo_col)
    return Response(geojson, status=status.HTTP_200_OK)
