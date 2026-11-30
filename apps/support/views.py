from rest_framework import viewsets

from common.drf import HasStaffPermission, get_or_404, paginate
from common.utils import APIResponse

from . import usecases
from .models import SupportTicket
from .serializers import (
    EventSerializer,
    MessageCreateSerializer,
    MessageSerializer,
    StaffUpdateSerializer,
    TicketCreateSerializer,
    TicketSerializer,
)


def _detail(ticket, staff=False):
    data = TicketSerializer(ticket).data
    msgs = ticket.messages.select_related("sender__account")
    if not staff:
        msgs = msgs.filter(is_internal=False)
    data["messages"] = MessageSerializer(msgs, many=True).data
    data["events"] = EventSerializer(ticket.events.all(), many=True).data
    return data


class TicketViewSet(viewsets.ViewSet):
    def list(self, request):
        qs = (
            SupportTicket.objects.filter(created_by=request.user)
            .select_related("created_by__account")
            .order_by("-created_at")
        )
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        return APIResponse.list(paginate(request, qs, TicketSerializer))

    def create(self, request):
        s = TicketCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        t = usecases.create_ticket(
            request.user,
            d["category"],
            d["subject"],
            d["description"],
            d.get("parent"),
            d.get("task"),
            d["priority"],
        )
        return APIResponse.created(_detail(t))

    def retrieve(self, request, pk=None):
        t = get_or_404(
            SupportTicket.objects.filter(created_by=request.user).select_related(
                "created_by__account"
            ),
            pk=pk,
        )
        return APIResponse.retrieve(_detail(t))

    def message(self, request, pk=None):
        s = MessageCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        m = usecases.add_message(
            request.user, pk, s.validated_data["message"], s.validated_data.get("attachment")
        )
        return APIResponse.created(MessageSerializer(m).data)

    def close(self, request, pk=None):
        t = get_or_404(SupportTicket.objects.filter(created_by=request.user), pk=pk)
        usecases.staff_update(request.user, t.pk, status="closed")
        return APIResponse.success(_detail(SupportTicket.objects.get(pk=pk)))


class AdminTicketViewSet(viewsets.ViewSet):
    permission_classes = [HasStaffPermission]
    staff_permission = "manage_support"

    def list(self, request):
        qs = SupportTicket.objects.select_related("created_by__account").order_by("-created_at")
        p = request.query_params
        for f in ("status", "priority", "category"):
            if p.get(f):
                qs = qs.filter(**{f: p[f]})
        if p.get("assigned_to"):
            qs = qs.filter(assigned_to_id=p["assigned_to"])
        if p.get("unassigned") in ("1", "true"):
            qs = qs.filter(assigned_to__isnull=True)
        return APIResponse.list(paginate(request, qs, TicketSerializer))

    def retrieve(self, request, pk=None):
        return APIResponse.retrieve(
            _detail(
                get_or_404(SupportTicket.objects.select_related("created_by__account"), pk=pk),
                staff=True,
            )
        )

    def partial_update(self, request, pk=None):
        s = StaffUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        t = usecases.staff_update(request.user, pk, **s.validated_data)
        return APIResponse.updated(_detail(t, staff=True))

    def message(self, request, pk=None):
        s = MessageCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        m = usecases.add_message(
            request.user, pk, d["message"], d.get("attachment"), staff=True, internal=d["internal"]
        )
        return APIResponse.created(MessageSerializer(m).data)
