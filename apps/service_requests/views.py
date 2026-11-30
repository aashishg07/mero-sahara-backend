from django.db.models import Prefetch, Q
from rest_framework import viewsets

from apps.families import permissions as fp
from apps.parents.access import accessible_parents, require_parent_permission
from apps.services.models import Service
from common.drf import HasStaffPermission, get_or_404, paginate
from common.utils import APIResponse

from . import marketplace, usecases
from .models import Quotation, RequestAttachment, RequestOffer, ServiceRequest
from .serializers import (
    AttachmentSerializer,
    AttachmentUploadSerializer,
    ClarifySerializer,
    ConvertSerializer,
    DecisionSerializer,
    EstimateQuerySerializer,
    EventSerializer,
    OfferAmountSerializer,
    OpenJobSerializer,
    QuotationSerializer,
    QuoteSerializer,
    RejectSerializer,
    RequestSerializer,
    RequestUpdateSerializer,
    RequestWriteSerializer,
)


def _base_qs():
    return ServiceRequest.objects.select_related(
        "parent", "service", "requested_by__account", "task"
    ).prefetch_related(
        Prefetch(
            "quotations",
            queryset=Quotation.objects.filter(status__in=Quotation.LIVE).prefetch_related(
                "approvals__decided_by__account"
            ),
            to_attr="live_quotations",
        ),
        Prefetch(
            "offers",
            queryset=RequestOffer.objects.select_related("assistant__user__account"),
            to_attr="prefetched_offers",
        ),
    )


def _visible(user):
    parent_ids = accessible_parents(user, fp.VIEW_QUOTATIONS).values_list("pk", flat=True)
    return _base_qs().filter(parent_id__in=list(parent_ids))


def _get(user, pk):
    obj = get_or_404(_visible(user), pk=pk)
    return obj


def _detail(obj):
    data = RequestSerializer(obj).data
    data["events"] = EventSerializer(obj.events.select_related("actor__account"), many=True).data
    return data


class RequestViewSet(viewsets.ViewSet):
    def list(self, request):
        qs = _visible(request.user).order_by("-created_at")
        p = request.query_params
        for f in ("status", "parent"):
            if p.get(f):
                qs = qs.filter(**{f"{f}_id" if f == "parent" else f: p[f]})
        if p.get("service"):
            qs = qs.filter(service_id=p["service"])
        return APIResponse.list(paginate(request, qs, RequestSerializer))

    def create(self, request):
        s = RequestWriteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = dict(s.validated_data)
        req = usecases.create_request(
            request.user,
            d.pop("parent"),
            d.pop("service"),
            family_id=d.pop("family", None),
            submit=d.pop("submit"),
            **d,
        )
        return APIResponse.created(_detail(_get(request.user, req.pk)))

    def retrieve(self, request, pk=None):
        return APIResponse.retrieve(_detail(_get(request.user, pk)))

    def partial_update(self, request, pk=None):
        s = RequestUpdateSerializer(data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        d = dict(s.validated_data)
        for k in ("parent", "family", "submit", "service"):
            d.pop(k, None)
        lat, lng = d.pop("latitude", None), d.pop("longitude", None)
        if lat is not None and lng is not None:
            from django.contrib.gis.geos import Point

            d["location"] = Point(lng, lat, srid=4326)
        usecases.update_request(request.user, pk, **d)
        return APIResponse.updated(_detail(_get(request.user, pk)))

    def submit(self, request, pk=None):
        _get(request.user, pk)
        usecases.submit_request(request.user, pk)
        return APIResponse.success(_detail(_get(request.user, pk)), message="Request submitted")

    def cancel(self, request, pk=None):
        _get(request.user, pk)
        usecases.cancel_request(request.user, pk, request.data.get("reason", ""))
        return APIResponse.success(_detail(_get(request.user, pk)), message="Request cancelled")

    def approve_quotation(self, request, pk=None):
        s = DecisionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.approve_quotation(request.user, pk, s.validated_data["comments"])
        return APIResponse.success(_detail(_get(request.user, pk)), message="Quotation approved")

    def reject_quotation(self, request, pk=None):
        s = RejectSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.reject_quotation(request.user, pk, s.validated_data["reason"])
        return APIResponse.success(_detail(_get(request.user, pk)), message="Quotation rejected")

    def estimate(self, request):
        """Suggested price for a service and duration (open job board)."""
        s = EstimateQuerySerializer(data=request.query_params)
        s.is_valid(raise_exception=True)
        svc = get_or_404(
            Service.objects.filter(is_active=True, category__is_active=True),
            pk=s.validated_data["service"],
        )
        return APIResponse.success(marketplace.estimate(svc, s.validated_data["minutes"]))

    def change_offer(self, request, pk=None):
        _get(request.user, pk)
        s = OfferAmountSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        marketplace.change_offer(request.user, pk, s.validated_data["amount"])
        return APIResponse.success(_detail(_get(request.user, pk)), message="Price updated")

    def accept_offer(self, request, pk=None, offer_id=None):
        _get(request.user, pk)
        _, task = marketplace.decide_offer(request.user, pk, offer_id, True)
        return APIResponse.success(
            _detail(_get(request.user, pk)), message=f"Price accepted — task {task.pk} created"
        )

    def decline_offer(self, request, pk=None, offer_id=None):
        _get(request.user, pk)
        marketplace.decide_offer(request.user, pk, offer_id, False, request.data.get("reason", ""))
        return APIResponse.success(_detail(_get(request.user, pk)), message="Price declined")

    def quotations(self, request, pk=None):
        req = _get(request.user, pk)
        qs = req.quotations.prefetch_related("approvals__decided_by__account")
        return APIResponse.list(paginate(request, qs, QuotationSerializer))

    def attachments(self, request, pk=None):
        req = _get(request.user, pk)
        if request.method == "POST":
            require_parent_permission(request.user, req.parent_id, fp.REQUEST_SERVICES)
            s = AttachmentUploadSerializer(data=request.data)
            s.is_valid(raise_exception=True)
            f = s.validated_data["file"]
            att = RequestAttachment.objects.create(
                request=req, file=f, original_name=f.name[:255], uploaded_by=request.user
            )
            return APIResponse.created(AttachmentSerializer(att).data)
        return APIResponse.list(paginate(request, req.attachments.all(), AttachmentSerializer))


class AdminRequestViewSet(viewsets.ViewSet):
    permission_classes = [HasStaffPermission]
    staff_permission = "manage_requests"

    def list(self, request):
        qs = _base_qs().order_by("-created_at")
        p = request.query_params
        if p.get("status"):
            qs = qs.filter(status=p["status"])
        if p.get("parent"):
            qs = qs.filter(parent_id=p["parent"])
        if p.get("search"):
            qs = qs.filter(
                Q(parent__full_name__icontains=p["search"])
                | Q(service__name__icontains=p["search"])
            )
        return APIResponse.list(paginate(request, qs, RequestSerializer))

    def retrieve(self, request, pk=None):
        return APIResponse.retrieve(_detail(get_or_404(_base_qs(), pk=pk)))

    def review(self, request, pk=None):
        usecases.start_review(request.user, pk)
        return APIResponse.success(_detail(get_or_404(_base_qs(), pk=pk)))

    def clarify(self, request, pk=None):
        s = ClarifySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.request_clarification(request.user, pk, s.validated_data["message"])
        return APIResponse.success(_detail(get_or_404(_base_qs(), pk=pk)))

    def reject(self, request, pk=None):
        s = RejectSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.reject_request(request.user, pk, s.validated_data["reason"])
        return APIResponse.success(_detail(get_or_404(_base_qs(), pk=pk)))

    def quote(self, request, pk=None):
        s = QuoteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = dict(s.validated_data)
        can_override = request.user.is_superuser or request.user.has_perm("accounts.manage_pricing")
        q = usecases.prepare_quotation(request.user, pk, allow_rate_override=can_override, **d)
        return APIResponse.created(QuotationSerializer(q).data)

    def quote_send(self, request, pk=None, quotation_id=None):
        get_or_404(Quotation.objects.filter(request_id=pk), pk=quotation_id)
        q = usecases.send_quotation(request.user, quotation_id)
        return APIResponse.success(QuotationSerializer(q).data)

    def quotations(self, request, pk=None):
        get_or_404(ServiceRequest.objects.all(), pk=pk)
        qs = Quotation.objects.filter(request_id=pk).prefetch_related(
            "approvals__decided_by__account"
        )
        return APIResponse.list(paginate(request, qs, QuotationSerializer))

    def suggested_assistants(self, request, pk=None):
        """Specialists for a request that is not a task yet (ranked like eligible-assistants)."""
        from apps.assignments.usecases import rank_assistants
        from apps.assignments.views import candidate_payload
        from apps.tasks.usecases import _schedule_for

        req = get_or_404(ServiceRequest.objects.select_related("service__category"), pk=pk)
        start, end = _schedule_for(req)
        ranked = rank_assistants(req.service, start, end, req.location)
        return APIResponse.list([candidate_payload(a, i) for a, i in ranked])

    def convert_to_task(self, request, pk=None):
        from apps.tasks.serializers import TaskSerializer
        from apps.tasks.usecases import create_task_from_request

        s = ConvertSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        task = create_task_from_request(request.user, pk, **s.validated_data)
        return APIResponse.created(TaskSerializer(task, context={"request": request}).data)


class AssistantJobViewSet(viewsets.ViewSet):
    """Open job board for verified assistants (matching requests only)."""

    def _out(self, request, assistant, req):
        return OpenJobSerializer(req, context={"assistant": assistant}).data

    def list(self, request):
        assistant, reqs = marketplace.open_requests_for(request.user)
        data = OpenJobSerializer(reqs, many=True, context={"assistant": assistant}).data
        return APIResponse.list(
            {
                "results": data,
                "count": len(data),
                "total_pages": 1,
                "current_page": 1,
                "page_size": len(data),
                "verified": assistant.is_verified,
            }
        )

    def retrieve(self, request, pk=None):
        assistant, req = marketplace.get_open_for(request.user, pk)
        return APIResponse.retrieve(self._out(request, assistant, req))

    def accept(self, request, pk=None):
        marketplace.get_open_for(request.user, pk)
        task = marketplace.accept_open(request.user, pk)
        return APIResponse.success({"task_id": task.pk}, message="The job is yours")

    def counter(self, request, pk=None):
        assistant, req = marketplace.get_open_for(request.user, pk)
        s = OfferAmountSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        marketplace.counter_offer(
            request.user, pk, s.validated_data["amount"], s.validated_data["note"]
        )
        req.refresh_from_db()
        return APIResponse.success(
            self._out(request, assistant, req), message="Sent to the family for approval"
        )

    def withdraw(self, request, pk=None):
        assistant, req = marketplace.get_open_for(request.user, pk)
        marketplace.withdraw_offer(request.user, pk)
        return APIResponse.success(self._out(request, assistant, req), message="Withdrawn")
