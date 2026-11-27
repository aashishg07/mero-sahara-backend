from dataclasses import asdict

from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny

from common.utils import NUMERIC_PK, Paginator
from common.utils.responses import APIResponse
from geodata.db.repository.federal_repo import FederalRepo
from geodata.domain.usecase.federal_usecase import FederalUseCase


class ProvinceViewSet(viewsets.ViewSet):
    permission_classes = [AllowAny]
    lookup_value_regex = NUMERIC_PK

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usecase = FederalUseCase(FederalRepo())

    @swagger_auto_schema(
        operation_description="Lean {id, label} page of provinces for dropdowns.",
        responses={200: "Paginated {id, label} rows"},
    )
    @action(detail=False, methods=["get"], url_path="lookup", url_name="lookup")
    def lookup(self, request):
        """Lean provinces picker feed, paginated and searchable."""
        return APIResponse.list(
            self.usecase.lookup_provinces(
                search=request.query_params.get("search"),
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
            )
        )

    @swagger_auto_schema(
        operation_description="List all provinces.", responses={200: "List of provinces"}
    )
    def list(self, request):
        """Paginated provinces.

        Was a bare JSON array. It now carries the same envelope as every other
        list endpoint in the project — see APIResponse.list / Paginator.
        """
        return APIResponse.list(
            self.usecase.get_provinces(
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
            )
        )

    @swagger_auto_schema(
        operation_description="Retrieve a province by its ID.",
        manual_parameters=[
            openapi.Parameter(
                "id", openapi.IN_PATH, type=openapi.TYPE_INTEGER, description="Province ID"
            )
        ],
        responses={200: "Province details", 404: "Not Found"},
    )
    def retrieve(self, request, pk=None):
        province = self.usecase.get_province(int(pk))
        if not province:
            return APIResponse.not_found("Province not found")
        return APIResponse.success(asdict(province))


class DistrictViewSet(viewsets.ViewSet):
    permission_classes = [AllowAny]
    lookup_value_regex = NUMERIC_PK

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usecase = FederalUseCase(FederalRepo())

    @swagger_auto_schema(
        operation_description="Lean {id, label} page of districts for dropdowns.",
        responses={200: "Paginated {id, label} rows"},
    )
    @action(detail=False, methods=["get"], url_path="lookup", url_name="lookup")
    def lookup(self, request):
        """Lean districts picker feed, paginated and searchable."""
        return APIResponse.list(
            self.usecase.lookup_districts(
                search=request.query_params.get("search"),
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
                province_cbs_code=request.query_params.get("province"),
            )
        )

    @swagger_auto_schema(
        operation_description="List districts, optionally filtered by province CBS code.",
        manual_parameters=[
            openapi.Parameter(
                "province",
                openapi.IN_QUERY,
                type=openapi.TYPE_INTEGER,
                description="Province CBS Code",
            )
        ],
        responses={200: "List of districts"},
    )
    def list(self, request):
        return APIResponse.list(
            self.usecase.get_districts(
                province_cbs_code=request.query_params.get("province"),
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
            )
        )

    @swagger_auto_schema(
        operation_description="Retrieve a district by its CBS code.",
        manual_parameters=[
            openapi.Parameter(
                "id", openapi.IN_PATH, type=openapi.TYPE_INTEGER, description="District CBS Code"
            )
        ],
        responses={200: "District details", 404: "Not Found"},
    )
    def retrieve(self, request, pk=None):
        district = self.usecase.get_district(int(pk))
        if not district:
            return APIResponse.not_found("District not found")
        return APIResponse.success(asdict(district))


class MunicipalityViewSet(viewsets.ViewSet):
    permission_classes = [AllowAny]
    lookup_value_regex = NUMERIC_PK

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usecase = FederalUseCase(FederalRepo())

    @swagger_auto_schema(
        operation_description="Lean {id, label} page of municipalities for dropdowns.",
        responses={200: "Paginated {id, label} rows"},
    )
    @action(detail=False, methods=["get"], url_path="lookup", url_name="lookup")
    def lookup(self, request):
        """Lean municipalities picker feed, paginated and searchable."""
        return APIResponse.list(
            self.usecase.lookup_municipalities(
                search=request.query_params.get("search"),
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
                district_cbs_code=request.query_params.get("district"),
                province_cbs_code=request.query_params.get("province"),
            )
        )

    @swagger_auto_schema(
        operation_description="List municipalities, optionally filtered by district or province CBS code.",
        manual_parameters=[
            openapi.Parameter(
                "district",
                openapi.IN_QUERY,
                type=openapi.TYPE_INTEGER,
                description="District CBS Code",
            ),
            openapi.Parameter(
                "province",
                openapi.IN_QUERY,
                type=openapi.TYPE_INTEGER,
                description="Province CBS Code",
            ),
        ],
        responses={200: "List of municipalities"},
    )
    def list(self, request):
        return APIResponse.list(
            self.usecase.get_municipalities(
                district_cbs_code=request.query_params.get("district"),
                province_cbs_code=request.query_params.get("province"),
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
            )
        )

    @swagger_auto_schema(
        operation_description="Retrieve a municipality by its CBS code.",
        manual_parameters=[
            openapi.Parameter(
                "id",
                openapi.IN_PATH,
                type=openapi.TYPE_INTEGER,
                description="Municipality CBS Code",
            )
        ],
        responses={200: "Municipality details", 404: "Not Found"},
    )
    def retrieve(self, request, pk=None):
        municipality = self.usecase.get_municipality(int(pk))
        if not municipality:
            return APIResponse.not_found("Municipality not found")
        return APIResponse.success(asdict(municipality))


class WardViewSet(viewsets.ViewSet):
    permission_classes = [AllowAny]
    lookup_value_regex = NUMERIC_PK

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usecase = FederalUseCase(FederalRepo())

    @swagger_auto_schema(
        operation_description="Lean {id, label} page of wards for dropdowns.",
        responses={200: "Paginated {id, label} rows"},
    )
    @action(detail=False, methods=["get"], url_path="lookup", url_name="lookup")
    def lookup(self, request):
        """Lean wards picker feed, paginated and searchable."""
        return APIResponse.list(
            self.usecase.lookup_wards(
                search=request.query_params.get("search"),
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
                municipality_cbs_code=request.query_params.get("municipality"),
            )
        )

    @swagger_auto_schema(
        operation_description="List wards, optionally filtered by municipality CBS code.",
        manual_parameters=[
            openapi.Parameter(
                "municipality",
                openapi.IN_QUERY,
                type=openapi.TYPE_INTEGER,
                description="Municipality CBS Code",
            )
        ],
        responses={200: "List of wards"},
    )
    def list(self, request):
        return APIResponse.list(
            self.usecase.get_wards(
                municipality_cbs_code=request.query_params.get("municipality"),
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
            )
        )

    @swagger_auto_schema(
        operation_description="Retrieve a ward by its ID.",
        manual_parameters=[
            openapi.Parameter(
                "id", openapi.IN_PATH, type=openapi.TYPE_INTEGER, description="Ward ID"
            )
        ],
        responses={200: "Ward details", 404: "Not Found"},
    )
    def retrieve(self, request, pk=None):
        ward = self.usecase.get_ward(int(pk))
        if not ward:
            return APIResponse.not_found("Ward not found")
        return APIResponse.success(asdict(ward))
