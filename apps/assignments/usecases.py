"""Eligibility, assignment, acknowledgement and reassignment (SRS §4.9–4.10, §9.3).

Concurrency: assigning and acknowledging lock the Task row and then the
Assistant row (always in that order), so two admins racing for the same
assistant, or the same task, serialise and the loser gets a clean 409. The
partial unique indexes (one open assignment per task, one active task per
assistant) are the backstop if application logic ever slips.
"""

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.assistants import usecases as assistant_uc
from apps.assistants.models import Assistant, AssistantSkill
from apps.assistants.tags import keywords_for_service, match_tags, tag_list
from apps.audit import services as audit
from apps.notifications import types as ntypes
from apps.notifications.services import notify, notify_staff
from apps.tasks import usecases as task_uc
from apps.tasks.models import Task
from common.exceptions import (
    ConflictException,
    InvalidInputException,
    ObjectNotFoundException,
)

from .models import TaskAssignment

T = Task.Status
BLOCKING_AVAILABILITY = (Assistant.Availability.UNAVAILABLE, Assistant.Availability.SUSPENDED)


def assert_no_overlap(assistant, start, end, exclude_task_id=None):
    qs = Task.objects.filter(
        assistant=assistant,
        status__in=Task.OCCUPYING_STATUSES,
        scheduled_start__lt=end,
        scheduled_end__gt=start,
    )
    if exclude_task_id:
        qs = qs.exclude(pk=exclude_task_id)
    clash = qs.first()
    if clash:
        raise ConflictException(f"The assistant already has task {clash.pk} during this time")


def assert_assignable(assistant: Assistant):
    if not assistant.is_verified:
        raise ConflictException("Only verified assistants can receive assignments")
    if assistant.availability_status in BLOCKING_AVAILABILITY:
        raise ConflictException(
            f"The assistant is {assistant.availability_status} and cannot be assigned"
        )


def eligible_assistants(task: Task):
    """Eligible assistants for an existing task (see rank_assistants)."""
    return rank_assistants(
        task.service,
        task.scheduled_start,
        task.scheduled_end,
        task.location,
        exclude_task_id=task.pk,
    )


def rank_assistants(service, start, end, location=None, exclude_task_id=None):
    """Verified, assignable assistants with no schedule clash, best matches first.

    Returns a list of (assistant, info). Ranking: specialty tags matching the
    service > category skill > inside a service area > lighter workload. The info
    flags are what the dashboard shows so an admin can decide; only verification,
    availability and schedule clashes are hard rules.
    """
    wanted = keywords_for_service(service)
    skilled = set(
        AssistantSkill.objects.filter(category_id=service.category_id).values_list(
            "assistant_id", flat=True
        )
    )
    busy_qs = Task.objects.filter(
        status__in=Task.OCCUPYING_STATUSES, scheduled_start__lt=end, scheduled_end__gt=start
    )
    if exclude_task_id:
        busy_qs = busy_qs.exclude(pk=exclude_task_id)
    busy = set(busy_qs.values_list("assistant_id", flat=True))
    qs = (
        Assistant.objects.filter(verification_status=Assistant.Verification.VERIFIED)
        .exclude(availability_status__in=BLOCKING_AVAILABILITY)
        .select_related("user__account")
        .prefetch_related("service_areas", "slots")
        .annotate(
            open_tasks=Count(
                "tasks", filter=Q(tasks__status__in=Task.OCCUPYING_STATUSES), distinct=True
            )
        )
    )
    weekday = start.astimezone(task_uc.KTM).weekday()
    start_t = start.astimezone(task_uc.KTM).time()
    end_t = end.astimezone(task_uc.KTM).time()
    out = []
    for a in qs:
        if a.pk in busy:
            continue
        area_match = None
        if location is not None:
            areas = [x for x in a.service_areas.all() if x.boundary is not None and x.is_active]
            if areas:
                area_match = any(x.boundary.contains(location) for x in areas)
        slots = list(a.slots.all())
        within = None
        if slots:
            within = any(
                s.weekday == weekday and s.start_time <= start_t and s.end_time >= end_t
                for s in slots
            )
        matched = match_tags(tag_list(a.specialties), wanted)
        out.append(
            (
                a,
                {
                    "specialty_match": bool(matched),
                    "matched_tags": matched,
                    "skill_match": a.pk in skilled,
                    "area_match": area_match,
                    "within_availability": within,
                    "open_tasks": a.open_tasks,
                },
            )
        )
    out.sort(
        key=lambda r: (
            -len(r[1]["matched_tags"]),
            not r[1]["skill_match"],
            r[1]["area_match"] is False,
            r[1]["open_tasks"],
            r[0].pk,
        )
    )
    return out


def _lock_pair(task_id, assistant_id):
    task = task_uc.lock_task(task_id)
    assistant = (
        Assistant.objects.select_for_update(of=("self",))
        .select_related("user__account")
        .filter(pk=assistant_id)
        .first()
    )
    if assistant is None:
        raise ObjectNotFoundException("Assistant not found")
    return task, assistant


@transaction.atomic
def assign(admin, task_id, assistant_id, note=""):
    task, assistant = _lock_pair(task_id, assistant_id)
    if task.status != T.AWAITING_ASSIGNMENT:
        raise ConflictException(f"A task that is {task.status} cannot be assigned; use reassign")
    assert_assignable(assistant)
    assert_no_overlap(assistant, task.scheduled_start, task.scheduled_end, exclude_task_id=task.pk)
    assignment = TaskAssignment.objects.create(
        task=task, assistant=assistant, assigned_by=admin, assignment_note=note[:500]
    )
    task.assistant = assistant
    task.save(update_fields=["assistant", "updated_at"])
    task_uc.transition(
        task, T.ASSIGNED, admin, "assigned", f"Assigned to {assistant.user.account.full_name}"
    )
    audit.record(admin, "task.assigned", task, new={"assistant": assistant.pk})
    notify(
        assistant.user,
        ntypes.ASSISTANT_ASSIGNED,
        "New assignment",
        f"{task.service.name} on {task.scheduled_start.astimezone(task_uc.KTM):%d %b %H:%M}. Please accept.",
        related=task,
        sms=True,
    )
    return assignment


@transaction.atomic
def claim(task_id, assistant_id, actor):
    """An assistant took an open job: assign and acknowledge in one step."""
    task, assistant = _lock_pair(task_id, assistant_id)
    if task.status != T.AWAITING_ASSIGNMENT:
        raise ConflictException(f"A task that is {task.status} cannot be taken")
    assert_assignable(assistant)
    assert_no_overlap(assistant, task.scheduled_start, task.scheduled_end, exclude_task_id=task.pk)
    assignment = TaskAssignment.objects.create(
        task=task,
        assistant=assistant,
        assigned_by=actor,
        status=TaskAssignment.Status.ACKNOWLEDGED,
        acknowledged_at=timezone.now(),
        assignment_note="Taken from the open job board",
    )
    task.assistant = assistant
    task.save(update_fields=["assistant", "updated_at"])
    name = assistant.user.account.full_name
    task_uc.transition(task, T.ASSIGNED, actor, "assigned", f"Taken by {name} (open job)")
    task_uc.transition(task, T.ACCEPTED, actor, "acknowledged", "Accepted on the open job board")
    audit.record(actor, "task.claimed", task, new={"assistant": assistant.pk})
    return assignment


@transaction.atomic
def reassign(admin, task_id, assistant_id, reason):
    if not (reason or "").strip():
        raise InvalidInputException("A reason is required to reassign")
    task, new_assistant = _lock_pair(task_id, assistant_id)
    if task.status not in (T.ASSIGNED, T.ACCEPTED, T.SCHEDULED):
        raise ConflictException("A task can only be reassigned before work starts")
    if task.assistant_id == new_assistant.pk:
        raise ConflictException("The task is already assigned to this assistant")
    assert_assignable(new_assistant)
    assert_no_overlap(
        new_assistant, task.scheduled_start, task.scheduled_end, exclude_task_id=task.pk
    )
    old_assistant = task.assistant
    now = timezone.now()
    TaskAssignment.objects.filter(task=task, status__in=TaskAssignment.OPEN).update(
        status=TaskAssignment.Status.REASSIGNED, ended_at=now, reassignment_reason=reason[:500]
    )
    assignment = TaskAssignment.objects.create(
        task=task,
        assistant=new_assistant,
        assigned_by=admin,
        assignment_note=f"Reassigned: {reason}"[:500],
    )
    task.assistant = new_assistant
    task.arrived_at = None
    task.save(update_fields=["assistant", "arrived_at", "updated_at"])
    task_uc.transition(task, T.ASSIGNED, admin, "reassigned", reason)
    audit.record(
        admin,
        "task.reassigned",
        task,
        old={"assistant": old_assistant.pk},
        new={"assistant": new_assistant.pk, "reason": reason},
    )
    if old_assistant:
        notify(
            old_assistant.user,
            ntypes.GENERAL,
            "Assignment removed",
            f"Task {task.pk} was reassigned.",
            related=task,
        )
        assistant_uc.sync_assigned_status(old_assistant.pk)
    notify(
        new_assistant.user,
        ntypes.ASSISTANT_ASSIGNED,
        "New assignment",
        f"{task.service.name}. Please accept.",
        related=task,
        sms=True,
    )
    return assignment


@transaction.atomic
def respond(user, task_id, accept: bool, reason=""):
    task = task_uc.lock_task(task_id)
    if task.assistant is None or task.assistant.user_id != user.pk:
        raise ObjectNotFoundException("Task not found")
    assistant = (
        Assistant.objects.select_for_update(of=("self",))
        .select_related("user__account")
        .get(pk=task.assistant_id)
    )
    assignment = (
        TaskAssignment.objects.select_for_update(of=("self",))
        .filter(task=task, assistant=assistant, status=TaskAssignment.Status.PENDING)
        .first()
    )
    if assignment is None or task.status != T.ASSIGNED:
        raise ConflictException("There is no pending assignment to respond to")
    now = timezone.now()
    if accept:
        # Re-validate: the assistant may have been suspended, or accepted an
        # overlapping job, since the admin assigned this one.
        assert_assignable(assistant)
        assert_no_overlap(
            assistant, task.scheduled_start, task.scheduled_end, exclude_task_id=task.pk
        )
        assignment.status, assignment.acknowledged_at = TaskAssignment.Status.ACKNOWLEDGED, now
        assignment.save(update_fields=["status", "acknowledged_at"])
        task_uc.transition(task, T.ACCEPTED, user, "acknowledged", "Assignment accepted")
        notify_staff(
            "manage_tasks",
            ntypes.ASSIGNMENT_ACCEPTED,
            "Assignment accepted",
            f"{assistant.user.account.full_name} accepted task {task.pk}.",
            related=task,
        )
        task_uc._notify_stakeholders(
            task,
            ntypes.ASSIGNMENT_ACCEPTED,
            "Assistant confirmed",
            f"{assistant.user.account.full_name} will help with {task.service.name}.",
        )
    else:
        if not (reason or "").strip():
            raise InvalidInputException("Please tell us why you are declining")
        assignment.status, assignment.ended_at, assignment.reassignment_reason = (
            TaskAssignment.Status.DECLINED,
            now,
            reason[:500],
        )
        assignment.save(update_fields=["status", "ended_at", "reassignment_reason"])
        task.assistant = None
        task.save(update_fields=["assistant", "updated_at"])
        task_uc.transition(task, T.AWAITING_ASSIGNMENT, user, "declined", reason)
        notify_staff(
            "manage_tasks",
            ntypes.GENERAL,
            "Assignment declined",
            f"Task {task.pk} was declined: {reason}",
            related=task,
        )
    audit.record(user, "assignment.accepted" if accept else "assignment.declined", assignment)
    return assignment
