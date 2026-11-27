# Vector Tile Implementation Guide

This document explains how to implement dynamic Mapbox Vector Tile (MVT) endpoints for any geospatial model in the system.

## Overview

The system uses a dynamic tile generation approach that works directly with Django QuerySets. This means any filtered data you have in a ViewSet can be converted into a vector tile without writing complex SQL or new API layers.

### Key Components

1. **`get_tile_response(queryset, z, x, y, ...)`**: The primary helper function that generates a DRF `Response` containing the tile binary data.
2. **`get_mvt_from_queryset(queryset, z, x, y, ...)`**: The core logic that calculates tile boundaries and executes PostGIS `ST_AsMVT`.

---

## Implementation Example

Suppose you have a new model called `ProjectSite` and you want to provide a vector tile endpoint for it.

### 1. The Model
Ensure your model has a `GeometryField`.

```python
from django.contrib.gis.db import models as geo_models


class ProjectSite(models.Model):
    name = models.CharField(max_length=100)
    status = models.CharField(max_length=20)
    location = geo_models.PointField(srid=4326)  # Or PolygonField
```

### 2. The ViewSet
Implement a custom action in your ViewSet that calls `get_tile_response`.

```python
from rest_framework import viewsets
from rest_framework.decorators import action
from common.tile.tile import get_tile_response, BinaryRenderer
from .models import ProjectSite


class ProjectSiteViewSet(viewsets.ModelViewSet):
    queryset = ProjectSite.objects.all()

    @action(
        detail=False,
        methods=["get"],
        # Match the standard z/x/y pattern
        url_path="tile/(?P<z>[0-9]+)/(?P<x>[0-9]+)/(?P<y>[0-9]+)",
        # Use BinaryRenderer to ensure data isn't wrapped in JSON
        renderer_classes=(BinaryRenderer,),
    )
    def vector_tile(self, request, z, x, y):
        # 1. Apply any filters from the request (search, ordering, status=active, etc.)
        queryset = self.filter_queryset(self.get_queryset())

        # 2. Return the tile response
        # Note: 'geo_col' should match your geometry field name in the model
        return get_tile_response(queryset=queryset, z=z, x=x, y=y, geo_col="location")
```

### 3. The URL
Register your ViewSet as usual.

```python
router.register(r"project-sites", ProjectSiteViewSet, basename="project-site")
```

Your tiles will now be available at: `/api/v1/project-sites/tile/{z}/{x}/{y}/`

---

## Advanced Features

### Automatic Filtering
Because you use `self.filter_queryset(self.get_queryset())`, any query parameters passed to the URL will automatically filter the features inside the tile. For example:
`GET /api/v1/project-sites/tile/10/123/456/?status=active` will only show active sites on the map.

### Caching
For production, it is highly recommended to wrap your tile generation in a cache layer similar to the `FederalVectorTileViewSet`:

```python
from django.core.cache import cache


def vector_tile(self, request, z, x, y):
    cache_key = f"tiles:projects:{z}:{x}:{y}:{request.query_params.urlencode()}"
    cached_data = cache.get(cache_key)

    if cached_data:
        return Response(cached_data, content_type="application/vnd.mapbox-vector-tile")

    response = get_tile_response(...)
    # Read the TTL from the setting; never hardcode it. The setting, this doc
    # and FederalVectorTileViewSet had drifted to two different numbers.
    cache.set(cache_key, response.data, timeout=settings.GEODATA_VECTOR_TILE_CACHE_TIMEOUT)
    return response
```

### Parameters for `get_tile_response`

| Parameter | Type | Description |
| :--- | :--- | :--- |
| `queryset` | QuerySet | The Django QuerySet containing the features to render. |
| `z, x, y` | int | Standard XYZ tile coordinates. |
| `geo_col` | str | The name of the geometry column in your database (default: `'boundary'`). |
| `limit` | int | Maximum number of features per tile (default: `-1` for all). |
| `offset` | int | Result offset for pagination within a tile (default: `0`). |
