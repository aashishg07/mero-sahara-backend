from rest_framework import viewsets

from apps.families import permissions as fp
from apps.parents.access import accessible_parents
from common.drf import HasStaffPermission, get_or_404, paginate
from common.utils import APIResponse

from . import usecases
from .models import EMERGENCY_DISCLAIMER, EmergencyIncident
from .serializers import (
    ActionCreateSerializer,
    ActionSerializer,
    IncidentSerializer,
    ReportSerializer,
)


def _qs():
    return EmergencyIncident.objects.select_related("parent", "reporter__account").prefetch_related(
        "actions__performed_by__account"
    )


def _visible(user):
    ids = list(accessible_parents(user, fp.VIEW_PARENT).values_list("pk", flat=True))
    from django.db.models import Q

    return _qs().filter(Q(parent_id__in=ids) | Q(reporter=user))


class EmergencyViewSet(viewsets.ViewSet):
    def disclaimer(self, request):
        return APIResponse.retrieve({"disclaimer": EMERGENCY_DISCLAIMER})

    def create(self, request):
        return self._report(request, None)

    def report_for_parent(self, request, pk=None):
        """POST /parents/{id}/emergency-reports/ — same as POST /emergencies/, parent preset."""
        return self._report(request, pk)

    def _report(self, request, pk):
        data = {**dict(request.data.items())}
        if pk is not None:  # POST /parents/{id}/emergency-reports/
            data["parent"] = pk
        s = ReportSerializer(data=data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        incident = usecases.report_incident(
            request.user,
            d["category"],
            d["description"],
            d.get("parent"),
            d.get("task"),
            d.get("latitude"),
            d.get("longitude"),
            d.get("attachment"),
        )
        return APIResponse.created(
            IncidentSerializer(_qs().get(pk=incident.pk)).data, message=EMERGENCY_DISCLAIMER
        )

    def list(self, request):
        qs = _visible(request.user).order_by("-created_at")
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        return APIResponse.list(paginate(request, qs, IncidentSerializer))

    def retrieve(self, request, pk=None):
        return APIResponse.retrieve(
            IncidentSerializer(get_or_404(_visible(request.user), pk=pk)).data
        )


class AdminEmergencyViewSet(viewsets.ViewSet):
    permission_classes = [HasStaffPermission]
    staff_permission = "manage_emergencies"

    def list(self, request):
        qs = _qs().order_by("-created_at")
        p = request.query_params
        if p.get("status"):
            qs = qs.filter(status=p["status"])
        if p.get("open") in ("1", "true"):
            qs = qs.filter(status__in=EmergencyIncident.OPEN)
        if p.get("category"):
            qs = qs.filter(category=p["category"])
        return APIResponse.list(paginate(request, qs, IncidentSerializer))

    def retrieve(self, request, pk=None):
        return APIResponse.retrieve(IncidentSerializer(get_or_404(_qs(), pk=pk)).data)

    def action(self, request, pk=None):
        s = ActionCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        a = usecases.record_action(
            request.user, pk, s.validated_data["action_type"], s.validated_data["description"]
        )
        return APIResponse.created(ActionSerializer(a).data)
