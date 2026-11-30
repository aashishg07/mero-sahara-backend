import threading

import pytest
from django.db import IntegrityError, connection, transaction
from django.urls import reverse

from apps.tasks.models import Task

from .factories import make_assistant

pytestmark = pytest.mark.django_db


def _new_task(w, day_offset=1, time="10:00:00"):
    from datetime import timedelta

    from django.utils import timezone

    from .factories import request_payload

    r = w.c_owner.post(
        reverse("requests"),
        request_payload(
            w.parent,
            w.svc,
            preferred_time=time,
            preferred_date=(timezone.localdate() + timedelta(days=day_offset)).isoformat(),
        ),
        format="json",
    )
    rid = r.data["id"]
    w.c_owner.post(reverse("request-submit", kwargs={"pk": rid}))
    w.c_admin.post(
        reverse("admin-request-quote", kwargs={"pk": rid}), {"estimated_hours": "2"}, format="json"
    )
    w.c_owner.post(reverse("request-approve-quotation", kwargs={"pk": rid}), {}, format="json")
    return w.c_admin.post(
        reverse("admin-request-convert", kwargs={"pk": rid}), {}, format="json"
    ).data["id"]


def _assign(w, task_id, assistant=None):
    return w.c_admin.post(
        reverse("admin-task-assign", kwargs={"pk": task_id}),
        {"assistant": (assistant or w.assistant).pk},
        format="json",
    )


def test_unverified_and_suspended_assistants_cannot_be_assigned(world, make_user):
    w = world
    t = _new_task(w)
    cat, area = w.cat, w.area
    unverified = make_assistant(make_user, cat, area, verified=False, name="New Person")
    assert _assign(w, t, unverified).status_code == 409
    w.assistant.verification_status = "suspended"
    w.assistant.availability_status = "suspended"
    w.assistant.save()
    assert _assign(w, t).status_code == 409
    eligible = w.c_admin.get(reverse("admin-task-eligible", kwargs={"pk": t})).data
    assert eligible == []


def test_overlapping_schedule_is_rejected_but_future_assignments_allowed(world):
    w = world
    t1, t2, t3 = (
        _new_task(w, 1, "10:00:00"),
        _new_task(w, 1, "11:00:00"),
        _new_task(w, 2, "10:00:00"),
    )
    assert _assign(w, t1).status_code == 201
    assert _assign(w, t2).status_code == 409  # 10:00-12:00 overlaps 11:00-13:00
    assert _assign(w, t3).status_code == 201  # a different day is fine


def test_one_active_task_enforced_by_backend_not_frontend(world):
    w = world
    t1, t2 = _new_task(w, 1, "09:00:00"), _new_task(w, 3, "09:00:00")
    for t in (t1, t2):
        assert _assign(w, t).status_code == 201
        assert w.c_asst.post(reverse("task-acknowledge", kwargs={"pk": t})).status_code == 200
    assert (
        w.c_asst.post(reverse("task-start", kwargs={"pk": t1}), {}, format="json").status_code
        == 200
    )
    r = w.c_asst.post(reverse("task-start", kwargs={"pk": t2}), {}, format="json")
    assert r.status_code == 409 and "active task" in r.data["message"]
    # and the database itself refuses a second active task for the assistant
    with pytest.raises(IntegrityError), transaction.atomic():
        Task.objects.filter(pk=t2).update(status="in_progress")


def test_reassignment_keeps_history_and_needs_a_reason(world, make_user):
    w = world
    t = _new_task(w)
    other = make_assistant(make_user, w.cat, w.area, name="Second Helper")
    _assign(w, t)
    assert (
        w.c_admin.post(
            reverse("admin-task-reassign", kwargs={"pk": t}), {"assistant": other.pk}, format="json"
        ).status_code
        == 400
    )
    r = w.c_admin.post(
        reverse("admin-task-reassign", kwargs={"pk": t}),
        {"assistant": other.pk, "reason": "first one sick"},
        format="json",
    )
    assert r.status_code == 201
    hist = w.c_admin.get(reverse("admin-task-item", kwargs={"pk": t})).data["assignments"]
    assert [a["status"] for a in hist] == ["pending", "reassigned"]
    assert hist[1]["reassignment_reason"] == "first one sick"


def test_decline_returns_task_to_the_queue(world):
    w = world
    t = _new_task(w)
    _assign(w, t)
    assert (
        w.c_asst.post(reverse("task-decline", kwargs={"pk": t}), {}, format="json").status_code
        == 400
    )
    assert (
        w.c_asst.post(
            reverse("task-decline", kwargs={"pk": t}), {"reason": "away"}, format="json"
        ).status_code
        == 200
    )
    assert Task.objects.get(pk=t).status == "awaiting_assignment"
    assert _assign(w, t).status_code == 201


def test_invalid_transitions_are_rejected(world):
    w = world
    t = _new_task(w)
    assert (
        w.c_asst.post(reverse("task-start", kwargs={"pk": t}), {}, format="json").status_code == 404
    )  # not their task
    _assign(w, t)
    assert (
        w.c_asst.post(reverse("task-start", kwargs={"pk": t}), {}, format="json").status_code == 409
    )  # not accepted yet
    w.c_asst.post(reverse("task-acknowledge", kwargs={"pk": t}))
    assert (
        w.c_asst.post(reverse("task-pause", kwargs={"pk": t}), {}, format="json").status_code == 409
    )
    assert (
        w.c_asst.post(
            reverse("task-complete", kwargs={"pk": t}), {"report": "x"}, format="json"
        ).status_code
        == 409
    )


@pytest.mark.django_db(transaction=True)
def test_concurrent_assignments_cannot_double_book(world):
    """Two admins race to give one assistant two overlapping tasks: exactly one wins."""
    w = world
    t1, t2 = _new_task(w, 1, "10:00:00"), _new_task(w, 1, "10:30:00")
    from rest_framework.test import APIClient

    results, barrier = [], threading.Barrier(2)

    def go(task_id):
        c = APIClient()
        c.force_authenticate(user=w.admin)
        try:
            barrier.wait(timeout=10)
            results.append(
                c.post(
                    reverse("admin-task-assign", kwargs={"pk": task_id}),
                    {"assistant": w.assistant.pk},
                    format="json",
                ).status_code
            )
        finally:
            connection.close()

    threads = [threading.Thread(target=go, args=(t,)) for t in (t1, t2)]
    [t.start() for t in threads]
    [t.join(20) for t in threads]
    assert sorted(results) == [201, 409], results
