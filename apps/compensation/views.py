from rest_framework import viewsets

from apps.assistants.views import IsAssistantAccount
from common.drf import HasStaffPermission, get_or_404, paginate
from common.utils import APIResponse

from . import usecases
from .models import AssistantPayout, Compensation
from .serializers import (
    CancelPayoutSerializer,
    CompensationSerializer,
    MarkPaidSerializer,
    PayoutCreateSerializer,
    PayoutSerializer,
)


def _comp_qs():
    return Compensation.objects.select_related(
        "assistant__user__account", "task__service"
    ).prefetch_related("adjustments", "payouts")


class AssistantEarningsViewSet(viewsets.ViewSet):
    permission_classes = [IsAssistantAccount]

    def _assistant(self, request):
        from apps.assistants.usecases import get_for_user

        return get_for_user(request.user)

    def earnings(self, request):
        return APIResponse.retrieve(usecases.earnings_summary(self._assistant(request)))

    def compensations(self, request):
        qs = _comp_qs().filter(assistant=self._assistant(request)).order_by("-approved_at")
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        return APIResponse.list(paginate(request, qs, CompensationSerializer))

    def compensation(self, request, pk=None):
        return APIResponse.retrieve(
            CompensationSerializer(
                get_or_404(_comp_qs().filter(assistant=self._assistant(request)), pk=pk)
            ).data
        )

    def payouts(self, request):
        qs = (
            AssistantPayout.objects.select_related("assistant__user__account")
            .filter(assistant=self._assistant(request))
            .order_by("-created_at")
        )
        return APIResponse.list(paginate(request, qs, PayoutSerializer))


class AdminCompensationViewSet(viewsets.ViewSet):
    permission_classes = [HasStaffPermission]
    staff_permissions = {
        "compensations": "manage_compensation",
        "compensation": "manage_compensation",
        "payouts": "manage_payouts",
        "payout_create": "manage_payouts",
        "mark_paid": "manage_payouts",
        "cancel": "manage_payouts",
    }

    def compensations(self, request):
        qs = _comp_qs().order_by("-approved_at")
        p = request.query_params
        if p.get("status"):
            qs = qs.filter(status=p["status"])
        if p.get("assistant"):
            qs = qs.filter(assistant_id=p["assistant"])
        return APIResponse.list(paginate(request, qs, CompensationSerializer))

    def compensation(self, request, pk=None):
        return APIResponse.retrieve(CompensationSerializer(get_or_404(_comp_qs(), pk=pk)).data)

    def payouts(self, request):
        qs = AssistantPayout.objects.select_related("assistant__user__account").order_by(
            "-created_at"
        )
        p = request.query_params
        if p.get("payout_status"):
            qs = qs.filter(payout_status=p["payout_status"])
        if p.get("assistant"):
            qs = qs.filter(assistant_id=p["assistant"])
        return APIResponse.list(paginate(request, qs, PayoutSerializer))

    def payout_create(self, request):
        s = PayoutCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        payout = usecases.record_payout(
            request.user,
            d["compensation"],
            d["amount"],
            d["payment_method"],
            d["transaction_reference"],
            d["notes"],
        )
        if d["mark_paid"]:
            payout = usecases.mark_paid(request.user, payout.pk)
        return APIResponse.created(PayoutSerializer(payout).data)

    def mark_paid(self, request, pk=None):
        s = MarkPaidSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return APIResponse.success(
            PayoutSerializer(
                usecases.mark_paid(request.user, pk, s.validated_data["transaction_reference"])
            ).data
        )

    def cancel(self, request, pk=None):
        s = CancelPayoutSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return APIResponse.success(
            PayoutSerializer(
                usecases.cancel_payout(
                    request.user, pk, s.validated_data["status"], s.validated_data["notes"]
                )
            ).data
        )
