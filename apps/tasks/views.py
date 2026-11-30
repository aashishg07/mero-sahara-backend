from rest_framework import viewsets

from apps.assignments import usecases as assignment_uc
from apps.families import permissions as fp
from apps.parents.access import accessible_parents, require_parent_permission
from common.drf import HasStaffPermission, get_or_404, paginate
from common.exceptions import InvalidInputException
from common.utils import APIResponse, Paginator

from . import timeline, tracking, usecases
from .models import Task, TaskLocation
from .serializers import (
    AssistantTaskSerializer,
    AttachmentSerializer,
    AttachmentUploadSerializer,
    CompleteSerializer,
    EventSerializer,
    LocationSerializer,
    PauseSerializer,
    ReasonSerializer,
    ResolveSerializer,
    ScheduleSerializer,
    TaskSerializer,
)


def _base():
    return Task.objects.select_related(
        "parent",
        "service__category",
        "assistant__user__account",
        "hours_approval",
        "invoice",
        "request",
    ).prefetch_related("parent__emergency_contacts")


def _is_assistant(user):
    return getattr(getattr(user, "account", None), "user_type", None) == "assistant"


def _visible(user):
    if _is_assistant(user):
        return _base().filter(assistant__user=user)
    ids = list(accessible_parents(user, fp.VIEW_TASKS).values_list("pk", flat=True))
    return _base().filter(parent_id__in=ids)


def _ser(request):
    return AssistantTaskSerializer if _is_assistant(request.user) else TaskSerializer


def _one(request, pk):
    return get_or_404(_visible(request.user), pk=pk)


def _out(request, pk):
    return _ser(request)(
        get_or_404(_visible(request.user), pk=pk), context={"request": request}
    ).data


def paginate_list(request, items):
    page, size = Paginator.get_page_number(request), Paginator.get_page_size(request)
    total = len(items)
    start = (page - 1) * size
    return {
        "links": {"next": None, "previous": None},
        "total_pages": Paginator.calculate_total_pages(total, size),
        "count": total,
        "current_page": page,
        "page_size": size,
        "results": items[start : start + size],
    }


class TaskViewSet(viewsets.ViewSet):
    def list(self, request):
        qs = _visible(request.user).order_by("-scheduled_start")
        p = request.query_params
        if p.get("status"):
            qs = qs.filter(status__in=p["status"].split(","))
        if p.get("parent"):
            qs = qs.filter(parent_id=p["parent"])
        if p.get("active") in ("1", "true"):
            qs = qs.exclude(status__in=["completed", "cancelled"])
        return APIResponse.list(paginate(request, qs, _ser(request)))

    def retrieve(self, request, pk=None):
        return APIResponse.retrieve(_out(request, pk))

    def events(self, request, pk=None):
        _one(request, pk)
        return APIResponse.list(
            paginate(
                request, _one(request, pk).events.select_related("actor__account"), EventSerializer
            )
        )

    def attachments(self, request, pk=None):
        task = _one(request, pk)
        if request.method == "POST":
            s = AttachmentUploadSerializer(data=request.data)
            s.is_valid(raise_exception=True)
            att = usecases.add_attachment(request.user, task.pk, **s.validated_data)
            return APIResponse.created(AttachmentSerializer(att).data)
        return APIResponse.list(paginate(request, task.attachments.all(), AttachmentSerializer))

    # ---- assistant actions
    def acknowledge(self, request, pk=None):
        assignment_uc.respond(request.user, pk, True)
        return APIResponse.success(_out(request, pk), message="Assignment accepted")

    def decline(self, request, pk=None):
        s = ReasonSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        assignment_uc.respond(request.user, pk, False, s.validated_data["reason"])
        return APIResponse.success({"id": int(pk), "declined": True}, message="Assignment declined")

    def arrive(self, request, pk=None):
        s = LocationSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.confirm_arrival_by_assistant(
            request.user, pk, s.validated_data.get("latitude"), s.validated_data.get("longitude")
        )
        return APIResponse.success(_out(request, pk))

    def start(self, request, pk=None):
        s = LocationSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        usecases.start_task(request.user, pk, d.get("latitude"), d.get("longitude"), d["source"])
        return APIResponse.success(_out(request, pk))

    def pause(self, request, pk=None):
        s = PauseSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.pause_task(request.user, pk, s.validated_data["reason"])
        return APIResponse.success(_out(request, pk))

    def resume(self, request, pk=None):
        usecases.resume_task(request.user, pk)
        return APIResponse.success(_out(request, pk))

    def complete(self, request, pk=None):
        s = CompleteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        usecases.complete_task(
            request.user, pk, d["report"], d["submit_hours"], d.get("latitude"), d.get("longitude")
        )
        return APIResponse.success(_out(request, pk), message="Task completed")

    # ---- live trip
    def start_trip(self, request, pk=None):
        s = LocationSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        tracking.start_trip(request.user, pk, d.get("latitude"), d.get("longitude"))
        return APIResponse.success(_out(request, pk), message="Trip started")

    def location(self, request, pk=None):
        s = LocationSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if d.get("latitude") is None or d.get("longitude") is None:
            raise InvalidInputException("latitude and longitude are required")
        tracking.record_travel(request.user, pk, d["latitude"], d["longitude"])
        return APIResponse.success({"ok": True})

    def tracking(self, request, pk=None):
        """Live trip for anyone who can see the task (family with view_tasks,
        the parent, the assistant)."""
        return APIResponse.retrieve(tracking.tracking(_one(request, pk)))

    # ---- family / parent actions
    def confirm_arrival(self, request, pk=None):
        _one(request, pk)
        usecases.confirm_arrival_by_parent(request.user, pk)
        return APIResponse.success(_out(request, pk))

    def confirm(self, request, pk=None):
        _one(request, pk)
        usecases.confirm_completion(request.user, pk)
        return APIResponse.success(_out(request, pk), message="Completion confirmed")

    def cancel(self, request, pk=None):
        _one(request, pk)
        s = ReasonSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.cancel_task(request.user, pk, s.validated_data["reason"])
        return APIResponse.success(_out(request, pk), message="Task cancelled")

    def dispute(self, request, pk=None):
        _one(request, pk)
        s = ReasonSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.mark_disputed(request.user, pk, s.validated_data["reason"])
        return APIResponse.success(_out(request, pk))


class ParentTaskViewSet(viewsets.ViewSet):
    """Parent-scoped views: task history and the care timeline."""

    def tasks(self, request, pk=None):
        require_parent_permission(request.user, pk, fp.VIEW_TASKS)
        qs = _base().filter(parent_id=pk).order_by("-scheduled_start")
        return APIResponse.list(paginate(request, qs, TaskSerializer))

    def timeline(self, request, pk=None):
        from datetime import date

        require_parent_permission(request.user, pk, fp.VIEW_TASKS)
        p = request.query_params

        def _d(v):
            try:
                return date.fromisoformat(v) if v else None
            except ValueError:
                raise InvalidInputException("Dates must be YYYY-MM-DD") from None

        entries = timeline.build_timeline(
            pk,
            date_from=_d(p.get("from")),
            date_to=_d(p.get("to")),
            category=p.get("category") or None,
            status=p.get("status") or None,
            assistant=p.get("assistant") or None,
        )
        return APIResponse.list(paginate_list(request, entries))


class AdminTaskViewSet(viewsets.ViewSet):
    permission_classes = [HasStaffPermission]
    staff_permission = "manage_tasks"

    def list(self, request):
        qs = _base().order_by("-scheduled_start")
        p = request.query_params
        if p.get("status"):
            qs = qs.filter(status__in=p["status"].split(","))
        if p.get("assistant"):
            qs = qs.filter(assistant_id=p["assistant"])
        if p.get("parent"):
            qs = qs.filter(parent_id=p["parent"])
        if p.get("from"):
            qs = qs.filter(scheduled_start__date__gte=p["from"])
        if p.get("to"):
            qs = qs.filter(scheduled_start__date__lte=p["to"])
        return APIResponse.list(paginate(request, qs, TaskSerializer))

    def retrieve(self, request, pk=None):
        from apps.assignments.serializers import AssignmentSerializer

        task = get_or_404(_base(), pk=pk)
        data = TaskSerializer(task).data
        data["assignments"] = AssignmentSerializer(
            task.assignments.select_related("assistant__user__account", "assigned_by__account"),
            many=True,
        ).data
        data["events"] = EventSerializer(
            task.events.select_related("actor__account"), many=True
        ).data
        return APIResponse.retrieve(data)

    def schedule(self, request, pk=None):
        s = ScheduleSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.set_schedule(
            request.user, pk, s.validated_data["scheduled_start"], s.validated_data["scheduled_end"]
        )
        return APIResponse.success(TaskSerializer(get_or_404(_base(), pk=pk)).data)

    def cancel(self, request, pk=None):
        s = ReasonSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.cancel_task(request.user, pk, s.validated_data["reason"], is_admin=True)
        return APIResponse.success(TaskSerializer(get_or_404(_base(), pk=pk)).data)

    def complete(self, request, pk=None):
        usecases.admin_complete(request.user, pk)
        return APIResponse.success(TaskSerializer(get_or_404(_base(), pk=pk)).data)

    def dispute(self, request, pk=None):
        s = ReasonSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.mark_disputed(request.user, pk, s.validated_data["reason"], is_admin=True)
        return APIResponse.success(TaskSerializer(get_or_404(_base(), pk=pk)).data)

    def resolve_dispute(self, request, pk=None):
        s = ResolveSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.resolve_dispute(
            request.user, pk, s.validated_data["outcome"], s.validated_data["note"]
        )
        return APIResponse.success(TaskSerializer(get_or_404(_base(), pk=pk)).data)

    def attachments(self, request, pk=None):
        task = get_or_404(_base(), pk=pk)
        if request.method == "POST":
            s = AttachmentUploadSerializer(data=request.data)
            s.is_valid(raise_exception=True)
            att = usecases.add_attachment(request.user, task.pk, is_admin=True, **s.validated_data)
            return APIResponse.created(AttachmentSerializer(att).data)
        return APIResponse.list(paginate(request, task.attachments.all(), AttachmentSerializer))

    def locations(self, request, pk=None):
        """Operations-only (SRS §10.3). Every read is audit-logged."""
        from apps.audit import services as audit

        task = get_or_404(_base(), pk=pk)
        audit.record(request.user, "task.locations_viewed", task)
        rows = TaskLocation.objects.filter(task=task)
        return APIResponse.list(
            [
                {
                    "latitude": str(r.latitude),
                    "longitude": str(r.longitude),
                    "context": r.context,
                    "recorded_at": r.recorded_at,
                }
                for r in rows
            ]
        )
