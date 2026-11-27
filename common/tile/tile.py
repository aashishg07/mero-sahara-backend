from math import atan, degrees, pi, sinh
from math import pow as math_pow

from django.contrib.gis.geos import Polygon
from django.db import connection
from rest_framework import status
from rest_framework.renderers import BaseRenderer
from rest_framework.response import Response


class BinaryRenderer(BaseRenderer):
    """
    Renderer for binary data.

    Only ever hands back bytes. `None` — which is what a 204 response carries —
    used to be returned as-is, and Django's HttpResponse content setter then
    coerced it with str(), so an empty tile was served as the 4-byte body
    `None` under a 204 that is required to have no body at all. A non-bytes,
    non-None payload (an error dict, say) is a caller mistake: this renderer
    cannot serialize it, so the view must select a JSON renderer for those
    responses — see FederalVectorTileViewSet.finalize_response.
    """

    media_type = "application/octet-stream"
    format = "binary"
    charset = None
    render_style = "binary"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        if data is None:
            return b""
        return data


class TileUtils:
    """
    Utility class for tile calculations.
    """

    @staticmethod
    def num_tiles(z):
        return math_pow(2, z)

    @staticmethod
    def mercator_to_lat(mercator_y):
        return degrees(atan(sinh(mercator_y)))

    @staticmethod
    def lat_edges(y, z):
        n = TileUtils.num_tiles(z)
        unit = 1 / n
        rel_y1 = y * unit
        rel_y2 = rel_y1 + unit
        lat1 = TileUtils.mercator_to_lat(pi * (1 - 2 * rel_y1))
        lat2 = TileUtils.mercator_to_lat(pi * (1 - 2 * rel_y2))
        return lat1, lat2

    @staticmethod
    def lon_edges(x, z):
        n = TileUtils.num_tiles(z)
        unit = 360 / n
        lon1 = -180 + x * unit
        lon2 = lon1 + unit
        return lon1, lon2

    @staticmethod
    def get_tile_bbox_wkt(x, y, z):
        lat1, lat2 = TileUtils.lat_edges(int(y), int(z))
        lon1, lon2 = TileUtils.lon_edges(int(x), int(z))
        # Returns (w, s, e, n) format for Polygon.from_bbox
        return Polygon.from_bbox((lon1, lat2, lon2, lat1)).wkt


class MVTGenerator:
    """
    Service class to generate Mapbox Vector Tiles from Django QuerySets.
    """

    def __init__(self, queryset, z, x, y, geo_col="boundary", limit=-1, offset=0):
        self.queryset = queryset
        self.model = queryset.model
        self.table = self.model._meta.db_table.replace('"', "")
        self.z = z
        self.x = x
        self.y = y
        self.geo_col = geo_col
        self.limit = limit
        self.offset = offset

    def _get_select_columns(self):
        """
        Extracts non-geometry columns for the SELECT statement.
        """
        columns = []
        for field in self.model._meta.get_fields():
            if hasattr(field, "get_attname_column"):
                _, column_name = field.get_attname_column()
                if column_name and column_name != self.geo_col:
                    columns.append(column_name)

        # Use Django's internal SQL builder to handle quoting
        select_qs = self.queryset.only(*columns)
        select_sql, _ = select_qs.query.sql_with_params()

        # Extract the columns from the SELECT statement
        # removeprefix, not lstrip: lstrip("SELECT ") strips any leading
        # character in the set {S,E,L,C,T,space}, which would corrupt a column
        # list whose first identifier begins with one of those letters.
        select_part = select_sql.split("FROM")[0].removeprefix("SELECT ").strip()
        return f"{select_part}," if select_part else ""

    def generate(self):
        """
        Executes the raw SQL to generate the MVT binary data.
        """
        bbox_wkt = TileUtils.get_tile_bbox_wkt(self.x, self.y, self.z)
        select_statement = self._get_select_columns()

        # Extract subquery for filters
        subquery_sql, subquery_params = self.queryset.values("pk").query.sql_with_params()

        limit_clause = "ALL" if self.limit == -1 else "%s"

        query = f"""
            SELECT NULL AS id, ST_AsMVT(q, 'default', 4096, 'mvt_geom')
            FROM (
                SELECT {select_statement}
                    ST_AsMVTGeom(
                        ST_Transform({self.table}.{self.geo_col}, 3857),
                        ST_Transform(ST_SetSRID(ST_GeomFromText(%s), 4326), 3857), 
                        4096, 0, false
                    ) AS mvt_geom
                FROM {self.table}
                WHERE ST_Intersects(
                    ST_Transform({self.table}.{self.geo_col}, 4326), 
                    ST_SetSRID(ST_GeomFromText(%s), 4326)
                )
                AND {self.table}.id IN ({subquery_sql})
                LIMIT {limit_clause}
                OFFSET %s
            ) AS q;
        """

        params = [bbox_wkt, bbox_wkt] + list(subquery_params)
        if self.limit != -1:
            params.append(self.limit)
        params.append(self.offset)

        with connection.cursor() as cursor:
            cursor.execute(query, params)
            result = cursor.fetchone()
            return result[1] if result else b""


def get_mvt_from_queryset(queryset, z, x, y, geo_col="boundary", limit=-1, offset=0):
    return MVTGenerator(queryset, z, x, y, geo_col, limit, offset).generate()


def get_tile_response(queryset, z, x, y, geo_col="boundary", limit=-1, offset=0):
    mvt = get_mvt_from_queryset(queryset, z, x, y, geo_col, limit, offset)
    return Response(
        mvt,
        content_type="application/vnd.mapbox-vector-tile",
        status=status.HTTP_200_OK if mvt else status.HTTP_204_NO_CONTENT,
    )
