"""Live trip tracking for families, start-time reminders, and no past times."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.notifications.models import Notification
from apps.tasks.models import Task, TaskReminder
from apps.tasks.tracking import send_reminders
from apps.tasks.usecases import KTM

from .factories import request_payload

pytestmark = pytest.mark.django_db


def _taken_task(w, **kw):
    r = w.c_owner.post(
        reverse("requests"),
        request_payload(w.parent, w.svc, submit=True, latitude=27.7000, longitude=85.3000, **kw),
        format="json",
    )
    assert r.status_code == 201, r.data
    t = w.c_asst.post(reverse("assistant-open-accept", kwargs={"pk": r.data["id"]}))
    assert t.status_code == 200, t.data
    return t.data["task_id"]


def test_family_tracks_assistant_only_during_trip(world):
    w = world
    tid = _taken_task(w)
    track = reverse("task-tracking", kwargs={"pk": tid})

    r = w.c_owner.get(track)
    assert r.status_code == 200, r.data
    assert r.data["phase"] == "not_started" and r.data["latest"] is None

    # sending positions before the trip is refused
    assert (
        w.c_asst.post(
            reverse("task-location", kwargs={"pk": tid}),
            {"latitude": 27.71, "longitude": 85.31},
            format="json",
        ).status_code
        == 409
    )

    r = w.c_asst.post(
        reverse("task-start-trip", kwargs={"pk": tid}),
        {"latitude": 27.7180, "longitude": 85.3240},
        format="json",
    )
    assert r.status_code == 200, r.data
    assert r.data["trip_started_at"]
    assert Notification.objects.filter(recipient=w.owner, title="Assistant is on the way").exists()

    r = w.c_owner.get(track).data
    assert r["phase"] == "on_the_way"
    assert r["latest"]["latitude"] == pytest.approx(27.718)
    assert r["distance_m"] > 2000 and r["eta_minutes"] >= 1
    assert r["destination"]["latitude"] == pytest.approx(27.7)

    # arrival ends sharing
    w.c_asst.post(
        reverse("task-arrive", kwargs={"pk": tid}),
        {"latitude": 27.7, "longitude": 85.3},
        format="json",
    )
    r = w.c_owner.get(track).data
    assert r["phase"] == "arrived" and r["latest"] is None
    assert (
        w.c_asst.post(
            reverse("task-location", kwargs={"pk": tid}),
            {"latitude": 27.7, "longitude": 85.3},
            format="json",
        ).status_code
        == 409
    )


def test_stranger_cannot_track(world, make_user, client_for):
    tid = _taken_task(world)
    stranger = client_for(make_user("customer"))
    assert stranger.get(reverse("task-tracking", kwargs={"pk": tid})).status_code == 404


def test_reminders_60_30_10_sent_once_each(world):
    w = world
    tid = _taken_task(w)
    task = Task.objects.get(pk=tid)
    start = task.scheduled_start

    assert send_reminders(now=start - timedelta(minutes=90)) == 0
    assert send_reminders(now=start - timedelta(minutes=59)) == 1
    assert send_reminders(now=start - timedelta(minutes=58)) == 0  # not again
    assert send_reminders(now=start - timedelta(minutes=29)) == 1
    assert send_reminders(now=start - timedelta(minutes=9)) == 1
    assert sorted(
        TaskReminder.objects.filter(task=task).values_list("minutes_before", flat=True)
    ) == [10, 30, 60]
    titles = set(
        Notification.objects.filter(recipient=w.assistant.user).values_list("title", flat=True)
    )
    assert {
        "Job starts in 60 minutes",
        "Job starts in 30 minutes",
        "Job starts in 10 minutes",
    } <= titles
    assert Notification.objects.filter(
        recipient=w.owner, title="Assistant due in 10 minutes"
    ).exists()


def test_late_task_gets_only_the_nearest_reminder(world):
    w = world
    tid = _taken_task(w)
    start = Task.objects.get(pk=tid).scheduled_start
    assert send_reminders(now=start - timedelta(minutes=8)) == 1
    titles = list(
        Notification.objects.filter(
            recipient=w.assistant.user, title__startswith="Job starts"
        ).values_list("title", flat=True)
    )
    assert titles == ["Job starts in 10 minutes"]


def test_request_time_today_must_be_in_the_future(world):
    w = world
    now = timezone.now().astimezone(KTM)
    if now.hour == 0:
        pytest.skip("needs an earlier time today")
    past = (now - timedelta(hours=1)).strftime("%H:%M:00") if now.hour >= 1 else "00:00:00"
    r = w.c_owner.post(
        reverse("requests"),
        request_payload(
            w.parent, w.svc, preferred_date=now.date().isoformat(), preferred_time=past
        ),
        format="json",
    )
    assert r.status_code == 400
    assert "later than now" in r.data["message"]
    r = w.c_owner.post(
        reverse("requests"),
        request_payload(
            w.parent, w.svc, preferred_date=now.date().isoformat(), preferred_time=None
        ),
        format="json",
    )
    assert r.status_code == 400
