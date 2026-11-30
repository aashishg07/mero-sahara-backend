from django.http import HttpResponse
from rest_framework import viewsets
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.families import permissions as fp
from apps.invoices import pdf
from apps.parents.access import accessible_parents
from common.drf import HasStaffPermission, get_or_404, paginate
from common.utils import APIResponse

from . import usecases
from .models import Payment, Refund
from .providers import _REGISTRY, enabled_providers
from .serializers import (
    ConfirmSerializer,
    InitiateSerializer,
    PaymentSerializer,
    RefundDecisionSerializer,
    RefundRequestSerializer,
    RefundSerializer,
    VerifySerializer,
)


def _qs():
    return Payment.objects.select_related("invoice")


def _visible(user):
    ids = list(accessible_parents(user, fp.VIEW_INVOICES).values_list("pk", flat=True))
    return _qs().filter(invoice__parent_id__in=ids)


class PaymentViewSet(viewsets.ViewSet):
    def providers(self, request):
        return APIResponse.list(
            [
                {"key": k, "label": _REGISTRY[k].label, "manual": _REGISTRY[k].manual}
                for k in enabled_providers()
            ]
        )

    def list(self, request):
        qs = _visible(request.user).order_by("-created_at")
        if request.query_params.get("invoice"):
            qs = qs.filter(invoice_id=request.query_params["invoice"])
        return APIResponse.list(paginate(request, qs, PaymentSerializer))

    def retrieve(self, request, pk=None):
        return APIResponse.retrieve(
            PaymentSerializer(get_or_404(_visible(request.user), pk=pk)).data
        )

    def initiate(self, request, invoice_id=None):
        s = InitiateSerializer(
            data={**dict(request.data.items()), **({"invoice": invoice_id} if invoice_id else {})}
        )
        s.is_valid(raise_exception=True)
        d = s.validated_data
        payment, created = usecases.initiate_payment(
            request.user,
            d["invoice"],
            d["provider"],
            d.get("amount"),
            d["payment_method"],
            d["idempotency_key"],
        )
        data = PaymentSerializer(payment).data
        return APIResponse.created(data) if created else APIResponse.success(data)

    def verify(self, request):
        s = VerifySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        payment = usecases.verify_payment(request.user, s.validated_data["payment"])
        return APIResponse.success(PaymentSerializer(payment).data)

    def receipt(self, request, pk=None):
        p = get_or_404(_visible(request.user), pk=pk)
        if p.status != "succeeded":
            return APIResponse.conflict("Only successful payments have a receipt")
        r = HttpResponse(pdf.receipt_pdf(p), content_type="application/pdf")
        r["Content-Disposition"] = f'attachment; filename="receipt-{p.pk}.pdf"'
        return r

    def refund(self, request, pk=None):
        get_or_404(_visible(request.user), pk=pk)
        s = RefundRequestSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        refund = usecases.request_refund(
            request.user, pk, s.validated_data.get("amount"), s.validated_data["reason"]
        )
        return APIResponse.created(RefundSerializer(refund).data)


class PaymentWebhookView(APIView):
    """POST /api/v1/payments/webhooks/{provider}/ — signature-authenticated, no user session."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes: list = []

    def post(self, request, provider):
        raw = request.body  # read before DRF parses the body
        _event, outcome = usecases.handle_webhook(provider, request.headers, raw)
        return APIResponse.success({"result": outcome})


class AdminPaymentViewSet(viewsets.ViewSet):
    permission_classes = [HasStaffPermission]
    staff_permissions = {
        "list": "manage_payments",
        "retrieve": "manage_payments",
        "confirm": "manage_payments",
        "reverify": "manage_payments",
        "refunds": "manage_refunds",
        "refund_decide": "manage_refunds",
    }

    def list(self, request):
        qs = _qs().order_by("-created_at")
        p = request.query_params
        for f in ("status", "provider"):
            if p.get(f):
                qs = qs.filter(**{f: p[f]})
        if p.get("invoice"):
            qs = qs.filter(invoice_id=p["invoice"])
        return APIResponse.list(paginate(request, qs, PaymentSerializer))

    def retrieve(self, request, pk=None):
        return APIResponse.retrieve(PaymentSerializer(get_or_404(_qs(), pk=pk)).data)

    def confirm(self, request, pk=None):
        s = ConfirmSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        return APIResponse.success(
            PaymentSerializer(
                usecases.admin_confirm_manual(
                    request.user, pk, d["transaction_reference"], d["confirm"], d["reason"]
                )
            ).data
        )

    def reverify(self, request, pk=None):
        get_or_404(_qs(), pk=pk)
        return APIResponse.success(PaymentSerializer(usecases.reverify(pk, request.user)).data)

    def refunds(self, request):
        qs = Refund.objects.select_related("payment").order_by("-created_at")
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        return APIResponse.list(paginate(request, qs, RefundSerializer))

    def refund_decide(self, request, pk=None):
        s = RefundDecisionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        return APIResponse.success(
            RefundSerializer(
                usecases.process_refund(
                    request.user, pk, d["approve"], d["note"], d["provider_refund_id"]
                )
            ).data
        )
