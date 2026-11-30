from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.notifications import types as ntypes
from apps.notifications.services import notify, notify_staff
from common.exceptions import ConflictException, InvalidInputException, ObjectNotFoundException

from .models import SupportMessage, SupportTicket, TicketEvent

S = SupportTicket.Status


def _event(ticket, actor, event, detail=""):
    TicketEvent.objects.create(ticket=ticket, actor=actor, event=event, detail=detail[:300])


@transaction.atomic
def create_ticket(
    user, category, subject, description, parent_id=None, task_id=None, priority="normal"
):
    from apps.families import permissions as fp
    from apps.parents.access import require_parent_permission
    from apps.tasks.models import Task

    if parent_id:
        require_parent_permission(user, parent_id, fp.VIEW_PARENT)
    if task_id:
        task = Task.objects.select_related("assistant").filter(pk=task_id).first()
        is_assignee = task and task.assistant and task.assistant.user_id == user.pk
        if task is None:
            raise ObjectNotFoundException("Task not found")
        if not is_assignee:
            require_parent_permission(user, task.parent_id, fp.VIEW_PARENT)
    ticket = SupportTicket.objects.create(
        created_by=user,
        category=category,
        subject=subject.strip(),
        description=description.strip(),
        parent_id=parent_id,
        task_id=task_id,
        priority=priority,
    )
    SupportMessage.objects.create(ticket=ticket, sender=user, message=description.strip())
    _event(ticket, user, "created")
    notify_staff(
        "manage_support",
        ntypes.GENERAL,
        "New support ticket",
        f"#{ticket.pk}: {subject}",
        related=ticket,
    )
    audit.record(user, "ticket.created", ticket)
    return ticket


@transaction.atomic
def add_message(user, ticket_id, message, attachment=None, staff=False, internal=False):
    ticket = SupportTicket.objects.select_for_update(of=("self",)).filter(pk=ticket_id).first()
    if ticket is None or (not staff and ticket.created_by_id != user.pk):
        raise ObjectNotFoundException("Ticket not found")
    if ticket.status == S.CLOSED:
        raise ConflictException("This ticket is closed")
    if not message.strip():
        raise InvalidInputException("Message cannot be empty")
    if internal and not staff:
        internal = False
    msg = SupportMessage.objects.create(
        ticket=ticket,
        sender=user,
        message=message.strip(),
        attachment=attachment,
        is_internal=internal,
    )
    if staff and not internal:
        if ticket.status in (S.OPEN, S.IN_PROGRESS):
            ticket.status = S.WAITING_ON_USER
        ticket.save(update_fields=["status", "updated_at"])
        notify(
            ticket.created_by,
            ntypes.SUPPORT_RESPONSE,
            "Support replied",
            message[:200],
            related=ticket,
        )
    elif not staff:
        if ticket.status in (S.WAITING_ON_USER, S.RESOLVED):
            _event(ticket, user, "reopened" if ticket.status == S.RESOLVED else "user_replied")
            ticket.status, ticket.resolved_at = S.IN_PROGRESS, None
            ticket.save(update_fields=["status", "resolved_at", "updated_at"])
        if ticket.assigned_to:
            notify(
                ticket.assigned_to, ntypes.GENERAL, "Ticket reply", f"#{ticket.pk}", related=ticket
            )
    return msg


@transaction.atomic
def staff_update(
    admin, ticket_id, status=None, priority=None, assigned_to=None, assign_to_me=False
):
    ticket = SupportTicket.objects.select_for_update(of=("self",)).filter(pk=ticket_id).first()
    if ticket is None:
        raise ObjectNotFoundException("Ticket not found")
    if status and status != ticket.status:
        if status not in S.values:
            raise InvalidInputException("Invalid status")
        _event(ticket, admin, "status", f"{ticket.status} → {status}")
        ticket.status = status
        ticket.resolved_at = timezone.now() if status in (S.RESOLVED, S.CLOSED) else None
        if status in (S.RESOLVED, S.CLOSED):
            notify(
                ticket.created_by,
                ntypes.SUPPORT_RESPONSE,
                f"Ticket {status}",
                f"#{ticket.pk}: {ticket.subject}",
                related=ticket,
            )
    if priority and priority != ticket.priority:
        if priority not in SupportTicket.Priority.values:
            raise InvalidInputException("Invalid priority")
        _event(ticket, admin, "priority", f"{ticket.priority} → {priority}")
        ticket.priority = priority
    if assign_to_me:
        assigned_to = admin.pk
    if assigned_to is not None and assigned_to != ticket.assigned_to_id:
        _event(ticket, admin, "assigned", str(assigned_to))
        ticket.assigned_to_id = assigned_to
    ticket.save()
    audit.record(
        admin, "ticket.updated", ticket, new={"status": ticket.status, "priority": ticket.priority}
    )
    return ticket
