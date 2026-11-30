"""Task lifecycle (SRS §4.11–4.12).

Every state change goes through `_transition`, which enforces the permitted
transition table and writes the TaskEvent in the same transaction.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from apps.assistants import usecases as assistant_uc
from apps.assistants.models import Assistant
from apps.audit import services as audit
from apps.families import permissions as fp
from apps.notifications import types as ntypes
from apps.notifications.services import notify, notify_staff
from apps.parents.access import parent_permissions
from apps.parents.models import ParentUserAccess
from apps.service_requests.models import Quotation, RequestEvent, ServiceRequest
from common.exceptions import (
    ConflictException,
    ForbiddenException,
    InvalidInputException,
    ObjectNotFoundException,
)

from .models import Task, TaskAttachment, TaskEvent, TaskLocation

T = Task.Status
KTM = ZoneInfo("Asia/Kathmandu")

TRANSITIONS = {
    T.CREATED: {T.AWAITING_ASSIGNMENT, T.CANCELLED},
    T.AWAITING_ASSIGNMENT: {T.ASSIGNED, T.CANCELLED},
    T.ASSIGNED: {T.ACCEPTED, T.AWAITING_ASSIGNMENT, T.ASSIGNED, T.CANCELLED},
    T.ACCEPTED: {T.SCHEDULED, T.IN_PROGRESS, T.ASSIGNED, T.AWAITING_ASSIGNMENT, T.CANCELLED},
    T.SCHEDULED: {T.IN_PROGRESS, T.ASSIGNED, T.AWAITING_ASSIGNMENT, T.CANCELLED},
    T.IN_PROGRESS: {T.PAUSED, T.AWAITING_COMPLETION_REVIEW, T.CANCELLED},
    T.PAUSED: {T.IN_PROGRESS, T.AWAITING_COMPLETION_REVIEW, T.CANCELLED},
    T.AWAITING_COMPLETION_REVIEW: {T.COMPLETED, T.DISPUTED},
    T.COMPLETED: {T.DISPUTED},
    T.DISPUTED: {T.COMPLETED, T.CANCELLED},
    T.CANCELLED: set(),
}


def log_event(task, event_type, actor, prev="", new="", description="", attachment=None):
    return TaskEvent.objects.create(
        task=task,
        event_type=event_type,
        actor=actor,
        previous_status=prev,
        new_status=new,
        description=description[:500],
        attachment=attachment,
    )


def transition(task: Task, to, actor, event_type, description="", attachment=None):
    to = T(to)
    if to not in TRANSITIONS[T(task.status)]:
        raise ConflictException(f"A task that is {task.status} cannot become {to.value}")
    prev = task.status
    task.status = to
    task.save(update_fields=["status", "updated_at"])
    log_event(task, event_type, actor, prev, to.value, description, attachment)


def lock_task(task_id) -> Task:
    task = (
        Task.objects.select_for_update(of=("self",))
        .select_related("parent", "service", "assistant__user__account")
        .filter(pk=task_id)
        .first()
    )
    if task is None:
        raise ObjectNotFoundException("Task not found")
    return task


def _assignee_task(user, task_id) -> tuple[Task, Assistant]:
    """Lock the task and make sure `user` is its current assistant."""
    task = lock_task(task_id)
    if task.assistant is None or task.assistant.user_id != user.pk:
        raise ObjectNotFoundException("Task not found")
    return task, task.assistant


def stakeholders(task, codes=(fp.VIEW_TASKS,)):
    """Users to notify about a task: family members holding any of `codes`, and
    parent-logins with access."""
    from apps.families.models import FamilyMembership

    users = {}
    for m in FamilyMembership.objects.filter(
        family_id=task.family_id, status="active"
    ).select_related("user"):
        if set(codes) & fp.membership_permissions(m):
            users[m.user_id] = m.user
    for a in ParentUserAccess.objects.filter(
        parent_id=task.parent_id, revoked_at__isnull=True, can_view_tasks=True
    ).select_related("user"):
        users[a.user_id] = a.user
    return list(users.values())


def _notify_stakeholders(task, ntype, title, message):
    for u in stakeholders(task):
        notify(u, ntype, title, message, related=task)


# ------------------------------------------------------------------ creation
def _schedule_for(req, start=None, end=None):
    if start is None:
        t = req.preferred_time or datetime.min.replace(hour=9).time()
        start = datetime.combine(req.preferred_date, t, tzinfo=KTM)
    if end is None:
        end = start + timedelta(minutes=req.expected_duration_minutes)
    if end <= start:
        raise InvalidInputException("scheduled_end must be after scheduled_start")
    return start, end


@transaction.atomic
def create_task_from_request(admin, request_id, scheduled_start=None, scheduled_end=None) -> Task:
    req = (
        ServiceRequest.objects.select_for_update(of=("self",))
        .select_related("parent", "service")
        .filter(pk=request_id)
        .first()
    )
    if req is None:
        raise ObjectNotFoundException("Request not found")
    if req.status != ServiceRequest.Status.APPROVED:
        raise ConflictException("Only an approved request can be converted to a task")
    quotation = Quotation.objects.filter(request=req, status=Quotation.Status.APPROVED).first()
    if quotation is None:
        raise ConflictException("The request has no approved quotation")
    start, end = _schedule_for(req, scheduled_start, scheduled_end)
    task = Task.objects.create(
        request=req,
        family_id=req.family_id,
        parent=req.parent,
        service=req.service,
        quotation=quotation,
        hourly_service_rate=quotation.hourly_service_rate,
        status=T.CREATED,
        scheduled_start=start,
        scheduled_end=end,
        location_address=req.location_address,
        location=req.location,
    )
    log_event(task, "created", admin, "", T.CREATED.value, "Created from approved request")
    transition(task, T.AWAITING_ASSIGNMENT, admin, "awaiting_assignment")
    prev = req.status
    req.status = ServiceRequest.Status.CONVERTED
    req.save(update_fields=["status", "updated_at"])
    RequestEvent.objects.create(
        request=req, actor=admin, from_status=prev, to_status=req.status, note=f"task {task.pk}"
    )
    audit.record(admin, "task.created", task, new={"request": req.pk})
    return task


@transaction.atomic
def set_schedule(admin, task_id, start, end):
    task = lock_task(task_id)
    if task.status in (
        T.IN_PROGRESS,
        T.PAUSED,
        T.AWAITING_COMPLETION_REVIEW,
        T.COMPLETED,
        T.CANCELLED,
        T.DISPUTED,
    ):
        raise ConflictException("The schedule of this task can no longer be changed")
    if end <= start:
        raise InvalidInputException("scheduled_end must be after scheduled_start")
    if task.assistant_id:
        from apps.assignments.usecases import assert_no_overlap

        assert_no_overlap(task.assistant, start, end, exclude_task_id=task.pk)
    old = {"start": task.scheduled_start.isoformat(), "end": task.scheduled_end.isoformat()}
    task.scheduled_start, task.scheduled_end = start, end
    if task.status == T.ACCEPTED:
        transition(task, T.SCHEDULED, admin, "scheduled", "Schedule confirmed")
    task.save()
    log_event(
        task,
        "schedule_changed",
        admin,
        task.status,
        task.status,
        f"{start:%Y-%m-%d %H:%M} → {end:%H:%M}",
    )
    audit.record(
        admin,
        "task.schedule_changed",
        task,
        old=old,
        new={"start": start.isoformat(), "end": end.isoformat()},
    )
    if task.assistant_id:
        notify(
            task.assistant.user,
            ntypes.GENERAL,
            "Schedule changed",
            f"Task {task.pk} was rescheduled.",
            related=task,
        )
    return task


# ------------------------------------------------------------------ execution
def _record_location(task, assistant, lat, lng, context):
    if lat is None or lng is None:
        return
    if not (-90 <= float(lat) <= 90 and -180 <= float(lng) <= 180):
        raise InvalidInputException("Invalid coordinates")
    TaskLocation.objects.create(
        task=task, assistant=assistant, latitude=lat, longitude=lng, context=context
    )


@transaction.atomic
def confirm_arrival_by_assistant(user, task_id, latitude=None, longitude=None):
    task, assistant = _assignee_task(user, task_id)
    if task.status not in (T.ACCEPTED, T.SCHEDULED):
        raise ConflictException("You can only report arrival at an accepted task")
    if task.arrived_at is None:
        task.arrived_at = timezone.now()
        task.save(update_fields=["arrived_at", "updated_at"])
        log_event(task, "arrived", user, task.status, task.status, "Assistant arrived")
        _record_location(task, assistant, latitude, longitude, "arrival")
        _notify_stakeholders(
            task,
            ntypes.ASSISTANT_ARRIVED,
            "Assistant arrived",
            f"{assistant.user.account.full_name} has arrived for {task.service.name}.",
        )
    return task


@transaction.atomic
def confirm_arrival_by_parent(user, task_id):
    task = lock_task(task_id)
    perms = parent_permissions(user, task.parent_id)
    if fp.VIEW_PARENT not in perms:
        raise ObjectNotFoundException("Task not found")
    if fp.CONFIRM_ARRIVAL not in perms:
        raise ForbiddenException("You cannot confirm arrival for this parent")
    if task.arrived_at is None:
        raise ConflictException("The assistant has not reported arrival yet")
    if task.arrival_confirmed_at is None:
        task.arrival_confirmed_by, task.arrival_confirmed_at = user, timezone.now()
        task.save(update_fields=["arrival_confirmed_by", "arrival_confirmed_at", "updated_at"])
        log_event(task, "arrival_confirmed", user, task.status, task.status, "Arrival confirmed")
    return task


@transaction.atomic
def start_task(user, task_id, latitude=None, longitude=None, source="mobile_app"):
    from apps.attendance import usecases as attendance

    task, assistant = _assignee_task(user, task_id)
    if task.status not in (T.ACCEPTED, T.SCHEDULED):
        raise ConflictException(f"A task that is {task.status} cannot be started")
    # Serialise every start for this assistant, then re-check eligibility: the
    # state may have changed since the assignment was accepted (SRS §4.9, §9.3).
    locked = Assistant.objects.select_for_update(of=("self",)).get(pk=assistant.pk)
    if not locked.is_verified:
        raise ForbiddenException("Only verified assistants can start tasks")
    if (
        Task.objects.filter(assistant=locked, status__in=Task.ACTIVE_STATUSES)
        .exclude(pk=task.pk)
        .exists()
    ):
        raise ConflictException(
            "You already have an active task. Finish it before starting another."
        )
    now = timezone.now()
    task.actual_start = now
    task.assistant = locked
    transition(task, T.IN_PROGRESS, user, "started", "Work started")
    task.save(update_fields=["actual_start", "updated_at"])
    attendance.start_session(task, locked, now, latitude, longitude, source)
    _record_location(task, locked, latitude, longitude, "start")
    assistant_uc.sync_assigned_status(locked.pk)
    audit.record(user, "task.started", task)
    _notify_stakeholders(
        task, ntypes.TASK_STARTED, "Task started", f"{task.service.name} has started."
    )
    return task


@transaction.atomic
def pause_task(user, task_id, reason=""):
    from apps.attendance import usecases as attendance

    task, assistant = _assignee_task(user, task_id)
    transition(task, T.PAUSED, user, "paused", reason)
    attendance.start_break(task, timezone.now(), reason)
    _notify_stakeholders(
        task, ntypes.TASK_PAUSED, "Task paused", f"{task.service.name} was paused."
    )
    return task


@transaction.atomic
def resume_task(user, task_id):
    from apps.attendance import usecases as attendance

    task, assistant = _assignee_task(user, task_id)
    if task.status != T.PAUSED:
        raise ConflictException("Only a paused task can be resumed")
    locked = Assistant.objects.select_for_update(of=("self",)).get(pk=assistant.pk)
    transition(task, T.IN_PROGRESS, user, "resumed")
    attendance.resume(task, locked, timezone.now())
    _notify_stakeholders(task, ntypes.TASK_RESUMED, "Task resumed", f"{task.service.name} resumed.")
    return task


@transaction.atomic
def complete_task(user, task_id, report, submit_hours=True, latitude=None, longitude=None):
    from apps.attendance import usecases as attendance

    task, assistant = _assignee_task(user, task_id)
    if not (report or "").strip():
        raise InvalidInputException("A completion report is required")
    if task.status not in (T.IN_PROGRESS, T.PAUSED):
        raise ConflictException("Only a task in progress can be completed")
    now = timezone.now()
    attendance.close_open_session(task, now, latitude, longitude)
    transition(
        task,
        T.AWAITING_COMPLETION_REVIEW,
        user,
        "completed_by_assistant",
        "Completion report submitted",
    )
    task.actual_end, task.completion_report, task.completion_submitted_at = now, report.strip(), now
    task.save(
        update_fields=["actual_end", "completion_report", "completion_submitted_at", "updated_at"]
    )
    _record_location(task, assistant, latitude, longitude, "complete")
    assistant_uc.sync_assigned_status(assistant.pk)
    audit.record(user, "task.completed", task)
    _notify_stakeholders(
        task,
        ntypes.TASK_COMPLETED,
        "Task completed",
        f"{task.service.name} is finished. Please review the report.",
    )
    notify_staff(
        "manage_attendance",
        ntypes.TASK_COMPLETED,
        "Task awaiting review",
        f"Task {task.pk} was completed.",
        related=task,
    )
    if submit_hours:
        attendance.submit_hours(user, task.pk, _locked_task=task)
    return task


@transaction.atomic
def confirm_completion(user, task_id):
    """A parent or authorised family member confirms the work was done."""
    task = lock_task(task_id)
    perms = parent_permissions(user, task.parent_id)
    if fp.VIEW_PARENT not in perms:
        raise ObjectNotFoundException("Task not found")
    if not ({fp.CONFIRM_COMPLETION, fp.CONFIRM_HOURS} & perms):
        raise ForbiddenException("You cannot confirm completion for this parent")
    if task.status != T.AWAITING_COMPLETION_REVIEW:
        raise ConflictException("This task is not awaiting completion review")
    task.completion_confirmed_by, task.completion_confirmed_at = user, timezone.now()
    task.save(update_fields=["completion_confirmed_by", "completion_confirmed_at", "updated_at"])
    transition(task, T.COMPLETED, user, "completion_confirmed", "Completion confirmed by family")
    audit.record(user, "task.completion_confirmed", task)
    return task


@transaction.atomic
def cancel_task(user, task_id, reason, is_admin=False):
    from apps.assignments.models import TaskAssignment

    if not (reason or "").strip():
        raise InvalidInputException("A reason is required")
    task = lock_task(task_id)
    if not is_admin:
        perms = parent_permissions(user, task.parent_id)
        if fp.VIEW_PARENT not in perms:
            raise ObjectNotFoundException("Task not found")
        if fp.REQUEST_SERVICES not in perms:
            raise ForbiddenException("You cannot cancel this task")
        if task.status in (T.IN_PROGRESS, T.PAUSED, T.AWAITING_COMPLETION_REVIEW, T.COMPLETED):
            raise ConflictException("Work has already started. Contact support to cancel.")
    if hasattr(task, "hours_approval") and task.hours_approval.status == "approved":
        raise ConflictException("Hours are already approved for this task")
    assistant_id = task.assistant_id
    if task.status in (T.IN_PROGRESS, T.PAUSED):
        from apps.attendance import usecases as attendance

        attendance.close_open_session(task, timezone.now())
    transition(task, T.CANCELLED, user, "cancelled", reason)
    TaskAssignment.objects.filter(task=task, status__in=TaskAssignment.OPEN).update(
        status=TaskAssignment.Status.CANCELLED, ended_at=timezone.now()
    )
    if assistant_id:
        assistant_uc.sync_assigned_status(assistant_id)
        notify(
            task.assistant.user,
            ntypes.GENERAL,
            "Task cancelled",
            f"Task {task.pk} was cancelled: {reason}",
            related=task,
        )
    audit.record(user, "task.cancelled", task, new={"reason": reason})
    return task


@transaction.atomic
def mark_disputed(user, task_id, reason, is_admin=False):
    task = lock_task(task_id)
    if not is_admin:
        perms = parent_permissions(user, task.parent_id)
        if fp.VIEW_PARENT not in perms:
            raise ObjectNotFoundException("Task not found")
        if not ({fp.REQUEST_SERVICES, fp.CONFIRM_HOURS, fp.CONFIRM_COMPLETION} & perms):
            raise ForbiddenException("You cannot dispute this task")
    transition(task, T.DISPUTED, user, "disputed", reason)
    audit.record(user, "task.disputed", task, new={"reason": reason})
    notify_staff(
        "manage_tasks", ntypes.GENERAL, "Task disputed", f"Task {task.pk}: {reason}", related=task
    )
    return task


@transaction.atomic
def resolve_dispute(admin, task_id, outcome, note):
    if outcome not in ("completed", "cancelled"):
        raise InvalidInputException("outcome must be completed or cancelled")
    task = lock_task(task_id)
    transition(
        task,
        T.COMPLETED if outcome == "completed" else T.CANCELLED,
        admin,
        "dispute_resolved",
        note,
    )
    audit.record(admin, "task.dispute_resolved", task, new={"outcome": outcome, "note": note})
    return task


@transaction.atomic
def admin_complete(admin, task_id):
    task = lock_task(task_id)
    transition(task, T.COMPLETED, admin, "completed_by_admin", "Marked completed by operations")
    audit.record(admin, "task.admin_completed", task)
    return task


def complete_after_hours_approval(task, admin):
    """Hours approval implies the work was reviewed: finish the task."""
    if task.status == T.AWAITING_COMPLETION_REVIEW:
        transition(task, T.COMPLETED, admin, "completed_by_hours_approval", "Hours approved")


@transaction.atomic
def add_attachment(user, task_id, file, attachment_type="evidence", description="", is_admin=False):
    task = lock_task(task_id)
    if not is_admin:
        if task.assistant is None or task.assistant.user_id != user.pk:
            raise ObjectNotFoundException("Task not found")
        if task.status not in (
            T.ACCEPTED,
            T.SCHEDULED,
            T.IN_PROGRESS,
            T.PAUSED,
            T.AWAITING_COMPLETION_REVIEW,
        ):
            raise ConflictException("Evidence cannot be added in the current state")
    att = TaskAttachment.objects.create(
        task=task,
        uploaded_by=user,
        file=file,
        attachment_type=attachment_type,
        description=description[:300],
    )
    log_event(
        task,
        "attachment_added",
        user,
        task.status,
        task.status,
        description or attachment_type,
        attachment=att,
    )
    return att
