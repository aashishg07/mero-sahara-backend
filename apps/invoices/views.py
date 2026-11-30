from django.http import HttpResponse
from rest_framework import viewsets

from apps.families import permissions as fp
from apps.parents.access import accessible_parents, require_parent_permission
from common.drf import HasStaffPermission, get_or_404, paginate
from common.utils import APIResponse

from . import pdf, usecases
from .models import Invoice
from .serializers import InvoiceSerializer


def _qs():
    return Invoice.objects.select_related(
        "parent", "customer__account", "task__service"
    ).prefetch_related("line_items")


def _visible(user):
    ids = accessible_parents(user, fp.VIEW_INVOICES).values_list("pk", flat=True)
    return _qs().filter(parent_id__in=list(ids))


def _pdf_response(content, name):
    r = HttpResponse(content, content_type="application/pdf")
    r["Content-Disposition"] = f'attachment; filename="{name}"'
    return r


class InvoiceViewSet(viewsets.ViewSet):
    def list(self, request):
        qs = _visible(request.user).order_by("-issued_at")
        p = request.query_params
        if p.get("status"):
            qs = qs.filter(status=p["status"])
        if p.get("parent"):
            qs = qs.filter(parent_id=p["parent"])
        return APIResponse.list(paginate(request, qs, InvoiceSerializer))

    def retrieve(self, request, pk=None):
        return APIResponse.retrieve(
            InvoiceSerializer(get_or_404(_visible(request.user), pk=pk)).data
        )

    def download(self, request, pk=None):
        inv = get_or_404(_visible(request.user), pk=pk)
        return _pdf_response(pdf.invoice_pdf(inv), f"{inv.invoice_number}.pdf")

    def by_task(self, request, task_id=None):
        from apps.tasks.models import Task

        task = get_or_404(Task.objects.all(), pk=task_id)
        require_parent_permission(request.user, task.parent_id, fp.VIEW_INVOICES)
        inv = get_or_404(_qs(), task_id=task_id)
        return APIResponse.retrieve(InvoiceSerializer(inv).data)


class AdminInvoiceViewSet(viewsets.ViewSet):
    permission_classes = [HasStaffPermission]
    staff_permission = "manage_invoices"

    def list(self, request):
        qs = _qs().order_by("-issued_at")
        p = request.query_params
        if p.get("status"):
            qs = qs.filter(status=p["status"])
        if p.get("customer"):
            qs = qs.filter(customer_id=p["customer"])
        if p.get("search"):
            qs = qs.filter(invoice_number__icontains=p["search"])
        return APIResponse.list(paginate(request, qs, InvoiceSerializer))

    def retrieve(self, request, pk=None):
        return APIResponse.retrieve(InvoiceSerializer(get_or_404(_qs(), pk=pk)).data)

    def download(self, request, pk=None):
        inv = get_or_404(_qs(), pk=pk)
        return _pdf_response(pdf.invoice_pdf(inv), f"{inv.invoice_number}.pdf")

    def generate(self, request, task_id=None):
        inv = usecases.generate_for_task(task_id, request.user)
        return APIResponse.created(InvoiceSerializer(_qs().get(pk=inv.pk)).data)
