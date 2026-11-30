from django.db import transaction
from django.utils import timezone
from rest_framework import viewsets

from apps.families import permissions as fp
from apps.parents.access import require_parent_permission
from apps.tasks import usecases as task_uc
from apps.tasks.models import Task
from common.drf import HasStaffPermission, get_or_404, paginate
from common.exceptions import ConflictException
from common.utils import APIResponse

from . import usecases
from .models import WorkBreak, WorkingHoursApproval, WorkSession
from .serializers import (
    AdjustHoursSerializer,
    ApprovalSerializer,
    ApproveHoursSerializer,
    BreakSerializer,
    ConfirmHoursSerializer,
    ReturnHoursSerializer,
    SessionSerializer,
    StartSessionSerializer,
    SubmitHoursSerializer,
)


def _approval_qs():
    return WorkingHoursApproval.objects.prefetch_related("adjustments__adjusted_by__account")


class AttendanceViewSet(viewsets.ViewSet):
    def _task_for_read(self, request, task_id):
        task = get_or_404(Task.objects.select_related("assistant"), pk=task_id)
        if not (task.assistant and task.assistant.user_id == request.user.pk):
            require_parent_permission(request.user, task.parent_id, fp.VIEW_TASKS)
        return task

    # --- sessions
    def session_start(self, request, task_id=None):
        """Start (or restart after an ended session) working on a task."""
        s = StartSessionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        task = get_or_404(Task.objects.all(), pk=task_id)
        with transaction.atomic():
            if task.status in (Task.Status.ACCEPTED, Task.Status.SCHEDULED):
                task_uc.start_task(
                    request.user,
                    task_id,
                    s.validated_data.get("latitude"),
                    s.validated_data.get("longitude"),
                )
            elif task.status == Task.Status.PAUSED:
                task_uc.resume_task(request.user, task_id)
            else:
                raise ConflictException(f"A work session cannot be started on a {task.status} task")
        session = (
            WorkSession.objects.prefetch_related("breaks")
            .filter(task_id=task_id, status="active")
            .first()
        )
        return APIResponse.created(SessionSerializer(session).data)

    def session_end(self, request, task_id=None, session_id=None):
        """End the session without completing the task (leave and come back later)."""
        with transaction.atomic():
            task, assistant = task_uc._assignee_task(request.user, task_id)
            session = get_or_404(
                WorkSession.objects.select_for_update(of=("self",)).filter(task=task), pk=session_id
            )
            if session.status != WorkSession.Status.ACTIVE:
                raise ConflictException("This session has already ended")
            usecases.close_open_session(task, timezone.now())
            if task.status == Task.Status.IN_PROGRESS:
                task_uc.transition(
                    task, Task.Status.PAUSED, request.user, "session_ended", "Work session ended"
                )
        session.refresh_from_db()
        return APIResponse.success(
            SessionSerializer(
                WorkSession.objects.prefetch_related("breaks").get(pk=session.pk)
            ).data
        )

    def sessions(self, request, task_id=None):
        task = self._task_for_read(request, task_id)
        return APIResponse.list(
            paginate(request, task.work_sessions.prefetch_related("breaks"), SessionSerializer)
        )

    def break_start(self, request, session_id=None):
        session = get_or_404(WorkSession.objects.select_related("task"), pk=session_id)
        task_uc.pause_task(request.user, session.task_id, request.data.get("reason", ""))
        brk = WorkBreak.objects.filter(work_session_id=session_id).order_by("-started_at").first()
        return APIResponse.created(BreakSerializer(brk).data)

    def break_end(self, request, session_id=None, break_id=None):
        session = get_or_404(WorkSession.objects.select_related("task"), pk=session_id)
        brk = get_or_404(WorkBreak.objects.filter(work_session=session), pk=break_id)
        if brk.ended_at is not None:
            raise ConflictException("This break has already ended")
        task_uc.resume_task(request.user, session.task_id)
        brk.refresh_from_db()
        return APIResponse.success(BreakSerializer(brk).data)

    # --- hours
    def hours(self, request, task_id=None):
        task = self._task_for_read(request, task_id)
        approval = _approval_qs().filter(task=task).first()
        live = usecases.task_net_seconds(task)
        return APIResponse.retrieve(
            {
                "approval": ApprovalSerializer(approval).data if approval else None,
                "recorded_seconds": live,
                "estimated_billable_hours": str(usecases.billable_hours(live)),
            }
        )

    def hours_submit(self, request, task_id=None):
        s = SubmitHoursSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        approval = usecases.submit_hours(request.user, task_id, s.validated_data["note"])
        return APIResponse.created(ApprovalSerializer(approval).data)

    def hours_confirm(self, request, task_id=None):
        s = ConfirmHoursSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        approval = usecases.confirm_hours(
            request.user, task_id, s.validated_data["confirm"], s.validated_data["comment"]
        )
        return APIResponse.success(ApprovalSerializer(approval).data)


class AdminAttendanceViewSet(viewsets.ViewSet):
    permission_classes = [HasStaffPermission]
    staff_permission = "manage_attendance"

    def list(self, request):
        qs = _approval_qs().order_by("-created_at")
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        return APIResponse.list(paginate(request, qs, ApprovalSerializer))

    def task_hours(self, request, task_id=None):
        task = get_or_404(Task.objects.all(), pk=task_id)
        approval = _approval_qs().filter(task=task).first()
        sessions = task.work_sessions.prefetch_related("breaks")
        return APIResponse.retrieve(
            {
                "approval": ApprovalSerializer(approval).data if approval else None,
                "sessions": SessionSerializer(sessions, many=True).data,
            }
        )

    def approve(self, request, task_id=None):
        s = ApproveHoursSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        a = usecases.approve_hours(
            request.user,
            task_id,
            s.validated_data.get("approved_hours"),
            s.validated_data["reason"],
        )
        return APIResponse.success(ApprovalSerializer(_approval_qs().get(pk=a.pk)).data)

    def adjust(self, request, task_id=None):
        s = AdjustHoursSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        a = usecases.adjust_approved_hours(
            request.user, task_id, s.validated_data["new_hours"], s.validated_data["reason"]
        )
        return APIResponse.success(ApprovalSerializer(_approval_qs().get(pk=a.pk)).data)

    def return_hours(self, request, task_id=None):
        s = ReturnHoursSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        a = usecases.return_hours(request.user, task_id, s.validated_data["reason"])
        return APIResponse.success(ApprovalSerializer(_approval_qs().get(pk=a.pk)).data)
