"""Live trip tracking and start-time reminders.

Trip: the assistant taps "Start trip" when leaving for an accepted task, the
app posts positions while they travel, and the family follows them on a map
until the assistant reports arrival — then sharing stops. Only "travel"
samples inside that window are ever shown to the family.

Reminders: a periodic job tells the assistant and the family 60, 30 and 10
minutes before the scheduled start. Each reminder is recorded (TaskReminder)
so it is sent once; a task created late gets only the nearest one.
"""

import math
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.notifications import types as ntypes
from apps.notifications.services import notify
from common.exceptions import ConflictException

from .models import Task, TaskLocation, TaskReminder
from .usecases import KTM, _assignee_task, _notify_stakeholders, _record_location, log_event

T = Task.Status
TRIP_STATUSES = (T.ACCEPTED, T.SCHEDULED)
REMINDER_MINUTES = (60, 30, 10)
# Straight-line distance ÷ this ≈ city travel time. An estimate, shown as such.
CITY_SPEED_KMH = 18
MIN_SAMPLE_SECONDS = 5


# ------------------------------------------------------------------ trip
@transaction.atomic
def start_trip(user, task_id, latitude=None, longitude=None):
    task, assistant = _assignee_task(user, task_id)
    if task.status not in TRIP_STATUSES:
        raise ConflictException("You can start the trip only for an accepted task")
    if task.arrived_at is not None:
        raise ConflictException("You have already arrived")
    if task.trip_started_at is None:
        task.trip_started_at = timezone.now()
        task.save(update_fields=["trip_started_at", "updated_at"])
        log_event(task, "trip_started", user, task.status, task.status, "Assistant is on the way")
        _notify_stakeholders(
            task,
            ntypes.ASSISTANT_ARRIVED,
            "Assistant is on the way",
            f"{assistant.user.account.full_name} has left for {task.service.name}. "
            "Open the task to track them live.",
        )
    _record_location(task, assistant, latitude, longitude, "travel")
    return task


@transaction.atomic
def record_travel(user, task_id, latitude, longitude):
    """A position sample while travelling (ignored if sent too often)."""
    task, assistant = _assignee_task(user, task_id)
    if task.trip_started_at is None or task.arrived_at is not None:
        raise ConflictException("Location is shared only between starting the trip and arriving")
    if task.status not in TRIP_STATUSES:
        raise ConflictException("This task is not waiting for your arrival")
    last = TaskLocation.objects.filter(task=task, context="travel").order_by("-recorded_at").first()
    if last and (timezone.now() - last.recorded_at).total_seconds() < MIN_SAMPLE_SECONDS:
        return task
    _record_location(task, assistant, latitude, longitude, "travel")
    return task


def _distance_m(lat1, lng1, lat2, lng2) -> float:
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def tracking(task: Task) -> dict:
    """What the family (and the assistant) see on the tracking map."""
    a = task.assistant
    dest = None
    if task.location is not None:
        dest = {"latitude": task.location.y, "longitude": task.location.x}
    sharing = (
        task.trip_started_at is not None
        and task.arrived_at is None
        and task.status in TRIP_STATUSES
    )
    latest = None
    if sharing:
        loc = (
            TaskLocation.objects.filter(
                task=task, context="travel", recorded_at__gte=task.trip_started_at
            )
            .order_by("-recorded_at")
            .first()
        )
        if loc:
            latest = {
                "latitude": float(loc.latitude),
                "longitude": float(loc.longitude),
                "recorded_at": loc.recorded_at,
            }
    distance = eta = None
    if latest and dest:
        distance = round(
            _distance_m(
                latest["latitude"], latest["longitude"], dest["latitude"], dest["longitude"]
            )
        )
        eta = max(1, math.ceil(distance / 1000 / CITY_SPEED_KMH * 60)) if distance > 50 else 0
    if task.arrived_at:
        phase = "arrived"
    elif sharing:
        phase = "on_the_way"
    elif task.status in TRIP_STATUSES:
        phase = "not_started"
    else:
        phase = "closed"
    return {
        "task": task.pk,
        "status": task.status,
        "phase": phase,
        "scheduled_start": task.scheduled_start,
        "trip_started_at": task.trip_started_at,
        "arrived_at": task.arrived_at,
        "assistant": {
            "id": a.pk,
            "full_name": a.user.account.full_name,
            "phone_number": a.user.account.phone_number,
        }
        if a
        else None,
        "destination": {**dest, "address": task.location_address} if dest else None,
        "destination_address": task.location_address,
        "latest": latest,
        "distance_m": distance,
        "eta_minutes": eta,
        "eta_is_estimate": True,
    }


# ------------------------------------------------------------------ reminders
def send_reminders(now=None) -> int:
    """Periodic job (every minute). Returns how many reminders were sent."""
    now = now or timezone.now()
    horizon = now + timedelta(minutes=max(REMINDER_MINUTES))
    tasks = (
        Task.objects.filter(
            status__in=(T.ASSIGNED, T.ACCEPTED, T.SCHEDULED),
            assistant__isnull=False,
            scheduled_start__gt=now,
            scheduled_start__lte=horizon,
        )
        .select_related("assistant__user__account", "service", "parent")
        .prefetch_related("reminders")
    )
    sent = 0
    for task in tasks:
        left = (task.scheduled_start - now).total_seconds() / 60
        due = [m for m in REMINDER_MINUTES if left <= m]
        done = {r.minutes_before for r in task.reminders.all()}
        if not due or min(due) in done:
            continue
        # Only the nearest reminder; mark the larger ones as passed.
        nearest = min(due)
        try:
            with transaction.atomic():
                for m in due:
                    if m not in done:
                        TaskReminder.objects.create(task=task, minutes_before=m)
        except IntegrityError:
            continue  # another worker sent it
        _remind(task, nearest)
        sent += 1
    return sent


def _remind(task, minutes):
    at = task.scheduled_start.astimezone(KTM).strftime("%H:%M")
    where = f" at {task.location_address}" if task.location_address else ""
    a = task.assistant
    tip = (
        " Tap Start trip when you leave."
        if task.status != T.ASSIGNED
        else " Please accept it first."
    )
    notify(
        a.user,
        ntypes.ASSISTANT_ASSIGNED,
        f"Job starts in {minutes} minutes",
        f"{task.service.name} for {task.parent.full_name} at {at}{where}.{tip}",
        related=task,
        sms=minutes == 60,
    )
    _notify_stakeholders(
        task,
        ntypes.ASSISTANT_ASSIGNED,
        f"Assistant due in {minutes} minutes",
        f"{a.user.account.full_name} is due at {at} for {task.service.name}. "
        "You can track them once they start the trip.",
    )
