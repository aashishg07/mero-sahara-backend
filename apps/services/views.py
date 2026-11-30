from django.db import transaction
from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.audit import services as audit
from common.drf import (
    HasStaffPermission,
    StaffCRUDViewSet,
    get_or_404,
    paginate,
)
from common.utils import APIResponse

from .models import PlatformConfig, Service, ServiceArea, ServiceCategory, ServiceRate
from .serializers import (
    PlatformConfigSerializer,
    ServiceAreaSerializer,
    ServiceCategorySerializer,
    ServiceRateSerializer,
    ServiceSerializer,
)


class CatalogViewSet(viewsets.ViewSet):
    """Read-only catalog for the mobile apps (active rows only)."""

    permission_classes = [IsAuthenticated]

    def categories(self, request):
        qs = ServiceCategory.objects.filter(is_active=True)
        return APIResponse.list(paginate(request, qs, ServiceCategorySerializer))

    def services(self, request):
        qs = Service.objects.filter(is_active=True, category__is_active=True).select_related(
            "category"
        )
        if request.query_params.get("category"):
            qs = qs.filter(category_id=request.query_params["category"])
        if request.query_params.get("search"):
            qs = qs.filter(name__icontains=request.query_params["search"])
        return APIResponse.list(paginate(request, qs, ServiceSerializer))

    def service_detail(self, request, pk=None):
        obj = get_or_404(
            Service.objects.filter(is_active=True, category__is_active=True).select_related(
                "category"
            ),
            pk=pk,
        )
        return APIResponse.retrieve(ServiceSerializer(obj).data)

    def areas(self, request):
        return APIResponse.list(
            paginate(request, ServiceArea.objects.filter(is_active=True), ServiceAreaSerializer)
        )


class AdminCategoryViewSet(StaffCRUDViewSet):
    model = ServiceCategory
    serializer_class = ServiceCategorySerializer
    staff_permission = "manage_services"
    search_fields = ("name",)
    filter_fields = ("is_active",)
    ordering = ("sort_order", "name")


class AdminServiceViewSet(StaffCRUDViewSet):
    model = Service
    serializer_class = ServiceSerializer
    staff_permission = "manage_services"
    search_fields = ("name",)
    filter_fields = ("is_active", "category")
    select_related = ("category",)
    ordering = ("category__sort_order", "name")

    def perform_create(self, serializer, request):
        # A service without a rate cannot be quoted; the first rate is set
        # through /admin/services/{id}/rates/ (needs manage_pricing).
        return serializer.save()


class AdminServiceAreaViewSet(StaffCRUDViewSet):
    model = ServiceArea
    serializer_class = ServiceAreaSerializer
    staff_permission = "manage_services"
    filter_fields = ("is_active",)
    ordering = ("name",)


class AdminServiceRateViewSet(viewsets.ViewSet):
    """Platform hourly service rate history — separate from assistant rates."""

    permission_classes = [HasStaffPermission]
    staff_permission = "manage_pricing"

    def list(self, request, service_id=None):
        service = get_or_404(Service.objects.all(), pk=service_id)
        return APIResponse.list(paginate(request, service.rates.all(), ServiceRateSerializer))

    @transaction.atomic
    def create(self, request, service_id=None):
        service = get_or_404(Service.objects.select_for_update(of=("self",)), pk=service_id)
        s = ServiceRateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        rate = ServiceRate.set_rate(
            service,
            s.validated_data["hourly_rate"],
            s.validated_data.get("effective_from"),
            created_by=request.user,
        )
        audit.record(
            request.user,
            "servicerate.created",
            rate,
            new={"service": service.pk, "hourly_rate": str(rate.hourly_rate)},
        )
        return APIResponse.created(ServiceRateSerializer(rate).data)


class AdminPlatformConfigViewSet(viewsets.ViewSet):
    permission_classes = [HasStaffPermission]
    staff_permissions = {"retrieve": "manage_pricing", "partial_update": "manage_pricing"}

    def retrieve(self, request):
        return APIResponse.retrieve(PlatformConfigSerializer(PlatformConfig.get()).data)

    @transaction.atomic
    def partial_update(self, request):
        cfg = PlatformConfig.get()
        old = PlatformConfigSerializer(cfg).data
        s = PlatformConfigSerializer(cfg, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        cfg = s.save(updated_by=request.user)
        audit.record(request.user, "platformconfig.updated", cfg, old=old, new=s.data)
        return APIResponse.updated(PlatformConfigSerializer(cfg).data)
