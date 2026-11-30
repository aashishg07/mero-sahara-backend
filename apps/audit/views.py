from rest_framework import viewsets

from common.drf import HasStaffPermission, paginate
from common.utils import APIResponse

from .models import AuditLog
from .serializers import AuditLogSerializer


class AdminAuditLogViewSet(viewsets.ViewSet):
    """GET /api/v1/admin/audit-logs/ — filter by action, entity_type, entity_id, actor, date."""

    permission_classes = [HasStaffPermission]
    staff_permission = "view_audit_logs"

    def list(self, request):
        qs = AuditLog.objects.select_related("actor")
        p = request.query_params
        for field in ("action", "entity_type", "entity_id"):
            if p.get(field):
                qs = qs.filter(**{field: p[field]})
        if p.get("actor"):
            qs = qs.filter(actor_id=p["actor"])
        if p.get("from"):
            qs = qs.filter(created_at__date__gte=p["from"])
        if p.get("to"):
            qs = qs.filter(created_at__date__lte=p["to"])
        return APIResponse.list(paginate(request, qs, AuditLogSerializer))
