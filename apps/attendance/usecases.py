"""Work sessions, breaks and the working-hours approval workflow (SRS §4.12–4.13).

Time is always the server's `timezone.now()` passed down from the use case;
there is no code path that accepts a client-supplied timestamp or duration.
"""

import math
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.audit import services as audit
from apps.families import permissions as fp
from apps.notifications import types as ntypes
from apps.notifications.services import notify, notify_staff
from apps.parents.access import parent_permissions
from apps.parents.models import ParentUserAccess
from apps.services.models import PlatformConfig
from common.exceptions import (
    ConflictException,
    ForbiddenException,
    InvalidInputException,
    ObjectNotFoundException,
)
from common.utils.money import seconds_to_hours

from .models import WorkBreak, WorkingHoursAdjustment, WorkingHoursApproval, WorkSession

AS = WorkingHoursApproval.Status


# ------------------------------------------------------------------ sessions & breaks
def _dec(v):
    return None if v is None else round(Decimal(str(v)), 6)


def start_session(task, assistant, now, lat=None, lng=None, source="mobile_app") -> WorkSession:
    try:
        with transaction.atomic():
            return WorkSession.objects.create(
                task=task,
                assistant=assistant,
                started_at=now,
                source=source[:20],
                start_latitude=_dec(lat),
                start_longitude=_dec(lng),
            )
    except IntegrityError:
        raise ConflictException("A work session is already open") from None


def open_session(task):
    return (
        WorkSession.objects.select_for_update(of=("self",))
        .filter(task=task, status=WorkSession.Status.ACTIVE)
        .first()
    )


def start_break(task, now, reason=""):
    session = open_session(task)
    if session is None:
        raise ConflictException("There is no open work session")
    try:
        with transaction.atomic():
            return WorkBreak.objects.create(
                work_session=session, started_at=now, reason=reason[:200]
            )
    except IntegrityError:
        raise ConflictException("A break is already in progress") from None


def _end_open_break(session, now):
    WorkBreak.objects.filter(work_session=session, ended_at__isnull=True).update(ended_at=now)


def resume(task, assistant, now):
    """Resume after a break (same session) or after the session was ended (new session)."""
    session = open_session(task)
    if session is None:
        return start_session(task, assistant, now)
    brk = WorkBreak.objects.filter(work_session=session, ended_at__isnull=True).first()
    if brk is None:
        raise ConflictException("The task is not on a break")
    brk.ended_at = now
    brk.save(update_fields=["ended_at"])
    return session


def net_seconds(session: WorkSession, until=None) -> int:
    """Elapsed time minus every break, with the open end clamped to `until`."""
    end = session.ended_at or until or timezone.now()
    total = (end - session.started_at).total_seconds()
    for b in session.breaks.all():
        b_end = b.ended_at or end
        total -= max(0.0, (min(b_end, end) - b.started_at).total_seconds())
    return max(0, int(total))


def close_open_session(task, now, lat=None, lng=None):
    session = open_session(task)
    if session is None:
        return None
    _end_open_break(session, now)
    session.refresh_from_db()
    session.ended_at, session.status = now, WorkSession.Status.ENDED
    session.end_latitude, session.end_longitude = _dec(lat), _dec(lng)
    session.calculated_duration = net_seconds(session, now)
    session.save()
    return session


def task_net_seconds(task) -> int:
    ended = (
        WorkSession.objects.filter(task=task, status=WorkSession.Status.ENDED).aggregate(
            s=Sum("calculated_duration")
        )["s"]
        or 0
    )
    live = open_session(task)
    return ended + (net_seconds(live) if live else 0)


def billable_hours(seconds: int, cfg: PlatformConfig = None) -> Decimal:
    """Net seconds → hours, applying the configured minimum and rounding-up step."""
    cfg = cfg or PlatformConfig.get()
    if seconds <= 0:
        return Decimal("0.00")
    minutes = math.ceil(seconds / 60)
    step = max(1, cfg.billing_rounding_minutes)
    minutes = math.ceil(minutes / step) * step
    minutes = max(minutes, cfg.minimum_billable_minutes)
    return seconds_to_hours(minutes * 60)


# ------------------------------------------------------------------ hours workflow
@transaction.atomic
def submit_hours(user, task_id, note="", _locked_task=None):
    from apps.tasks.models import Task
    from apps.tasks.usecases import lock_task

    task = _locked_task or lock_task(task_id)
    if task.assistant is None or task.assistant.user_id != user.pk:
        raise ObjectNotFoundException("Task not found")
    if task.status != Task.Status.AWAITING_COMPLETION_REVIEW:
        raise ConflictException("Submit hours after completing the task")
    if open_session(task):
        raise ConflictException("End your work session before submitting hours")
    seconds = task_net_seconds(task)
    if seconds <= 0:
        raise InvalidInputException("No working time was recorded for this task")
    cfg = PlatformConfig.get()
    hours = billable_hours(seconds, cfg)
    approval = (
        WorkingHoursApproval.objects.select_for_update(of=("self",)).filter(task=task).first()
    )
    initial = (
        AS.SUBMITTED
        if cfg.hours_confirmation == PlatformConfig.HoursConfirmation.ADMIN_ONLY
        else AS.AWAITING_CONFIRMATION
    )
    if approval is None:
        approval = WorkingHoursApproval.objects.create(
            task=task,
            submitted_hours=hours,
            calculated_hours=hours,
            status=initial,
            assistant_note=note[:500],
        )
    else:
        if approval.status not in (AS.RETURNED, AS.DISPUTED):
            raise ConflictException("Hours were already submitted for this task")
        approval.submitted_hours = approval.calculated_hours = hours
        approval.status, approval.assistant_note = initial, note[:500]
        approval.save()
    audit.record(user, "hours.submitted", approval, new={"hours": str(hours), "seconds": seconds})
    notify_staff(
        "manage_attendance",
        ntypes.HOURS_SUBMITTED,
        "Hours submitted",
        f"Task {task.pk}: {hours} h",
        related=task,
    )
    if initial == AS.AWAITING_CONFIRMATION:
        for u in _confirmers(task, cfg):
            notify(
                u,
                ntypes.HOURS_SUBMITTED,
                "Please confirm hours",
                f"{hours} hours were recorded for {task.service.name}.",
                related=task,
            )
    return approval


def _confirmers(task, cfg):
    from apps.tasks.usecases import stakeholders

    if cfg.hours_confirmation == PlatformConfig.HoursConfirmation.PARENT:
        return [
            a.user
            for a in ParentUserAccess.objects.filter(
                parent_id=task.parent_id, revoked_at__isnull=True, can_confirm_completion=True
            ).select_related("user")
        ]
    return list(stakeholders(task, codes=(fp.CONFIRM_HOURS,)))


@transaction.atomic
def confirm_hours(user, task_id, confirm=True, comment=""):
    """Parent/customer confirmation step — only when the configured workflow asks for it."""
    from apps.tasks.usecases import lock_task

    task = lock_task(task_id)
    perms = parent_permissions(user, task.parent_id)
    if fp.VIEW_PARENT not in perms:
        raise ObjectNotFoundException("Task not found")
    cfg = PlatformConfig.get()
    if cfg.hours_confirmation == PlatformConfig.HoursConfirmation.ADMIN_ONLY:
        raise ConflictException("Hours confirmation is not enabled")
    is_parent_login = ParentUserAccess.objects.filter(
        parent_id=task.parent_id, user=user, revoked_at__isnull=True
    ).exists()
    if cfg.hours_confirmation == PlatformConfig.HoursConfirmation.PARENT:
        if not (is_parent_login and fp.CONFIRM_COMPLETION in perms):
            raise ForbiddenException("Only the parent can confirm hours")
    elif fp.CONFIRM_HOURS not in perms:
        raise ForbiddenException("You cannot confirm hours")
    approval = (
        WorkingHoursApproval.objects.select_for_update(of=("self",)).filter(task=task).first()
    )
    if approval is None or approval.status != AS.AWAITING_CONFIRMATION:
        raise ConflictException("There are no hours awaiting confirmation")
    approval.confirmed_by, approval.confirmed_at, approval.confirmation_comment = (
        user,
        timezone.now(),
        comment[:500],
    )
    approval.status = AS.CONFIRMED if confirm else AS.DISPUTED
    approval.save()
    audit.record(
        user, "hours.confirmed" if confirm else "hours.disputed", approval, new={"comment": comment}
    )
    notify_staff(
        "manage_attendance",
        ntypes.GENERAL,
        "Hours " + ("confirmed" if confirm else "disputed"),
        f"Task {task.pk}: {comment}",
        related=task,
    )
    return approval


@transaction.atomic
def approve_hours(admin, task_id, approved_hours=None, reason=""):
    from apps.compensation import usecases as compensation
    from apps.invoices import usecases as invoices
    from apps.tasks.usecases import complete_after_hours_approval, lock_task

    task = lock_task(task_id)
    approval = (
        WorkingHoursApproval.objects.select_for_update(of=("self",)).filter(task=task).first()
    )
    if approval is None:
        raise ConflictException("No hours have been submitted for this task")
    if approval.status == AS.APPROVED:
        raise ConflictException("These hours are already approved")
    if approval.status not in (AS.SUBMITTED, AS.CONFIRMED):
        raise ConflictException(f"Hours that are {approval.status} cannot be approved yet")
    final = (
        approval.calculated_hours
        if approved_hours is None
        else Decimal(approved_hours).quantize(Decimal("0.01"))
    )
    if final <= 0:
        raise InvalidInputException("approved_hours must be positive")
    if final != approval.calculated_hours:
        if not (reason or "").strip():
            raise InvalidInputException(
                "A reason is required when approving different hours than calculated"
            )
        WorkingHoursAdjustment.objects.create(
            approval=approval,
            previous_hours=approval.calculated_hours,
            new_hours=final,
            reason=reason[:500],
            adjusted_by=admin,
        )
        approval.adjustment_reason = reason[:500]
    approval.approved_hours, approval.status = final, AS.APPROVED
    approval.reviewed_by, approval.reviewed_at = admin, timezone.now()
    approval.save()
    complete_after_hours_approval(task, admin)
    # Same transaction: approval, compensation and (if ready) invoice commit together.
    compensation.create_for_approved_hours(task, approval, admin)
    audit.record(
        admin,
        "hours.approved",
        approval,
        new={"approved_hours": str(final), "calculated": str(approval.calculated_hours)},
    )
    if task.assistant:
        notify(
            task.assistant.user,
            ntypes.HOURS_APPROVED,
            "Hours approved",
            f"{final} hours were approved for task {task.pk}.",
            related=task,
        )
    invoices.try_generate_for_task(task.pk, admin)
    return approval


@transaction.atomic
def return_hours(admin, task_id, reason):
    from apps.tasks.usecases import lock_task

    if not (reason or "").strip():
        raise InvalidInputException("A reason is required")
    task = lock_task(task_id)
    approval = (
        WorkingHoursApproval.objects.select_for_update(of=("self",)).filter(task=task).first()
    )
    if approval is None or approval.status in (AS.APPROVED, AS.RETURNED):
        raise ConflictException("These hours cannot be returned")
    approval.status, approval.adjustment_reason = AS.RETURNED, reason[:500]
    approval.reviewed_by, approval.reviewed_at = admin, timezone.now()
    approval.save()
    audit.record(admin, "hours.returned", approval, new={"reason": reason})
    if task.assistant:
        notify(task.assistant.user, ntypes.GENERAL, "Hours returned", reason, related=task)
    return approval


@transaction.atomic
def adjust_approved_hours(admin, task_id, new_hours, reason):
    """Correct hours AFTER approval. Leaves an adjustment row and a compensation
    adjustment; the approved original stays visible in the history."""
    from apps.compensation import usecases as compensation
    from apps.invoices.models import Invoice
    from apps.tasks.usecases import lock_task

    if not (reason or "").strip():
        raise InvalidInputException("A reason is required")
    new_hours = Decimal(new_hours).quantize(Decimal("0.01"))
    if new_hours <= 0:
        raise InvalidInputException("Hours must be positive")
    task = lock_task(task_id)
    approval = (
        WorkingHoursApproval.objects.select_for_update(of=("self",)).filter(task=task).first()
    )
    if approval is None or approval.status != AS.APPROVED:
        raise ConflictException("Only approved hours can be adjusted this way")
    if Invoice.objects.filter(task=task).exists():
        raise ConflictException(
            "An invoice was already issued for this task. Use a refund/credit for the customer and a compensation adjustment for the assistant."
        )
    if new_hours == approval.approved_hours:
        raise ConflictException("The hours are unchanged")
    WorkingHoursAdjustment.objects.create(
        approval=approval,
        previous_hours=approval.approved_hours,
        new_hours=new_hours,
        reason=reason[:500],
        adjusted_by=admin,
        after_approval=True,
    )
    previous = approval.approved_hours
    approval.approved_hours, approval.adjustment_reason = new_hours, reason[:500]
    approval.save()
    compensation.adjust_for_hours_change(task, previous, new_hours, reason, admin)
    audit.record(
        admin,
        "hours.adjusted_after_approval",
        approval,
        old={"hours": str(previous)},
        new={"hours": str(new_hours), "reason": reason},
    )
    return approval
