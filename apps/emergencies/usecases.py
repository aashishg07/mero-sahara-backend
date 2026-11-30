from django.contrib.gis.geos import Point
from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.families import permissions as fp
from apps.notifications import types as ntypes
from apps.notifications.services import notify, notify_staff
from apps.parents.access import parent_permissions
from common.exceptions import ConflictException, InvalidInputException, ObjectNotFoundException

from .models import EmergencyIncident, EmergencyIncidentAction

A = EmergencyIncidentAction.ActionType
S = EmergencyIncident.Status


def _who_can_report(user, parent_id, task_id):
    """Parent logins and family members (any access to the parent), or the
    assistant currently assigned to a task for that parent."""
    from apps.tasks.models import Task

    if fp.VIEW_PARENT in parent_permissions(user, parent_id):
        return True
    if task_id:
        t = Task.objects.select_related("assistant").filter(pk=task_id, parent_id=parent_id).first()
        return bool(t and t.assistant and t.assistant.user_id == user.pk)
    return False


@transaction.atomic
def report_incident(
    user,
    category,
    description,
    parent_id=None,
    task_id=None,
    latitude=None,
    longitude=None,
    attachment=None,
):
    from apps.tasks.models import Task

    if task_id and not parent_id:
        task = Task.objects.filter(pk=task_id).first()
        if task is None:
            raise ObjectNotFoundException("Task not found")
        parent_id = task.parent_id
    if not parent_id:
        raise InvalidInputException("parent (or task) is required")
    if not _who_can_report(user, parent_id, task_id):
        raise ObjectNotFoundException("Parent not found")
    if not description.strip():
        raise InvalidInputException("Please describe what happened")
    location = None
    if latitude is not None and longitude is not None:
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise InvalidInputException("Invalid coordinates")
        location = Point(longitude, latitude, srid=4326)
    incident = EmergencyIncident.objects.create(
        reporter=user,
        parent_id=parent_id,
        task_id=task_id,
        category=category,
        description=description.strip(),
        location=location,
    )
    if attachment is not None:
        incident.attachments.create(file=attachment, uploaded_by=user)
    audit.record(
        user, "emergency.reported", incident, new={"category": category, "parent": parent_id}
    )
    notify_staff(
        "manage_emergencies",
        ntypes.EMERGENCY_SUBMITTED,
        "EMERGENCY REPORT",
        f"{incident.get_category_display()}: {description[:150]}",
        related=incident,
    )
    # Tell the family (everyone with access to the parent) except the reporter.
    from apps.families.models import FamilyMembership
    from apps.parents.models import ParentFamily, ParentUserAccess

    recipients = {}
    fam_ids = ParentFamily.objects.filter(parent_id=parent_id, status="active").values_list(
        "family_id", flat=True
    )
    for m in FamilyMembership.objects.filter(
        family_id__in=list(fam_ids), status="active"
    ).select_related("user"):
        recipients[m.user_id] = m.user
    for a in ParentUserAccess.objects.filter(
        parent_id=parent_id, revoked_at__isnull=True
    ).select_related("user"):
        recipients[a.user_id] = a.user
    recipients.pop(user.pk, None)
    for u in recipients.values():
        notify(
            u,
            ntypes.EMERGENCY_SUBMITTED,
            "Emergency reported",
            f"{incident.get_category_display()} for the parent you care for.",
            related=incident,
            sms=True,
        )
    return incident


_STATUS_BY_ACTION = {A.ACKNOWLEDGED: S.ACKNOWLEDGED, A.RESOLVED: S.RESOLVED, A.CLOSED: S.CLOSED}


@transaction.atomic
def record_action(admin, incident_id, action_type, description=""):
    incident = (
        EmergencyIncident.objects.select_for_update(of=("self",)).filter(pk=incident_id).first()
    )
    if incident is None:
        raise ObjectNotFoundException("Incident not found")
    if action_type not in A.values:
        raise InvalidInputException("Unknown action type")
    if incident.status == S.CLOSED:
        raise ConflictException("This incident is closed")
    if (
        action_type in (A.RESOLVED, A.CLOSED, A.NOTE)
        and not description.strip()
        and action_type != A.NOTE
    ):
        raise InvalidInputException("A description is required")
    action = EmergencyIncidentAction.objects.create(
        incident=incident, action_type=action_type, description=description, performed_by=admin
    )
    now = timezone.now()
    new = _STATUS_BY_ACTION.get(A(action_type))
    if new is None and action_type != A.NOTE and incident.status in (S.REPORTED, S.ACKNOWLEDGED):
        new = S.IN_PROGRESS
    if new:
        incident.status = new
        if new == S.ACKNOWLEDGED and incident.acknowledged_at is None:
            incident.acknowledged_at = now
        if new in (S.RESOLVED, S.CLOSED):
            incident.resolved_at = incident.resolved_at or now
        incident.save()
    audit.record(
        admin, "emergency.action", incident, new={"action": action_type, "description": description}
    )
    notify(
        incident.reporter,
        ntypes.GENERAL,
        "Update on your emergency report",
        f"{action.get_action_type_display()}. {description[:150]}",
        related=incident,
    )
    return action
