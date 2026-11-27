# GeoJSON Implementation Guide

This document explains how to implement dynamic GeoJSON endpoints that work with any Django QuerySet.

## Overview

Similar to the Vector Tile system, the GeoJSON generator performs all the work inside the database using PostGIS. This allows for extremely fast serialization of large geospatial datasets.

### Key Components

1. **`get_geojson_response(queryset, geo_col='boundary')`**: A helper function that returns a DRF `Response` containing a GeoJSON `FeatureCollection`.
2. **`get_geojson_from_queryset(queryset, geo_col='boundary')`**: Returns the GeoJSON as a Python dictionary.

---

## Usage Example

### 1. ViewSet

```python
from rest_framework import viewsets
from rest_framework.decorators import action
from common.geojson.geojson import get_geojson_response
from .models import ProjectSite


class ProjectSiteViewSet(viewsets.ModelViewSet):
    queryset = ProjectSite.objects.all()

    @action(detail=False, methods=["get"], url_path="geojson")
    def to_geojson(self, request):
        queryset = self.filter_queryset(self.get_queryset())
        return get_geojson_response(queryset, geo_col="location")
```

---

## Usage with Filters

Since it uses `filter_queryset`, you can use it with search and filter backends:

The resulting GeoJSON will only contain the matching features.
