from datetime import date

from rest_framework import viewsets

from apps.audit import services as audit
from common.drf import HasStaffPermission
from common.exceptions import InvalidInputException, ObjectNotFoundException
from common.utils import APIResponse

from . import registry
from .exports import EXPORTERS


class AdminReportViewSet(viewsets.ViewSet):
    permission_classes = [HasStaffPermission]
    staff_permissions = {
        "dashboard": "view_dashboard",
        "index": "view_reports",
        "report": "view_reports",
    }

    def dashboard(self, request):
        return APIResponse.retrieve(registry.dashboard())

    def index(self, request):
        return APIResponse.list(
            [
                {
                    "key": k,
                    "title": fn.__name__.replace("_", " ").title(),
                    "formats": ["json", *EXPORTERS],
                }
                for k, fn in registry.REPORTS.items()
            ]
        )

    def report(self, request, name=None):
        fn = registry.REPORTS.get(name)
        if fn is None:
            raise ObjectNotFoundException("Unknown report")

        def _d(v):
            try:
                return date.fromisoformat(v) if v else None
            except ValueError:
                raise InvalidInputException("Dates must be YYYY-MM-DD") from None

        report = fn(_d(request.query_params.get("from")), _d(request.query_params.get("to")))
        fmt = request.query_params.get("export", "json")
        if fmt == "json":
            return APIResponse.retrieve(report)
        if fmt not in EXPORTERS:
            raise InvalidInputException("export must be json, csv, xlsx or pdf")
        audit.record(request.user, "report.exported", ("Report", name), new={"format": fmt})
        return EXPORTERS[fmt](report, name)
