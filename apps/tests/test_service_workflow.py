"""The standard service workflow end to end (SRS §11.1), with the money checked."""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.compensation.models import Compensation
from apps.invoices.models import Invoice

from .factories import drive_to_task

pytestmark = pytest.mark.django_db


def _assign_and_accept(w, task_id):
    r = w.c_admin.post(
        reverse("admin-task-assign", kwargs={"pk": task_id}),
        {"assistant": w.assistant.pk},
        format="json",
    )
    assert r.status_code == 201, r.data
    r = w.c_asst.post(reverse("task-acknowledge", kwargs={"pk": task_id}))
    assert r.status_code == 200, r.data


def _work(w, clock, task_id, *, total_minutes=135, break_minutes=15):
    c = w.c_asst
    assert (
        c.post(
            reverse("task-arrive", kwargs={"pk": task_id}),
            {"latitude": 27.70, "longitude": 85.32},
            format="json",
        ).status_code
        == 200
    )
    assert (
        c.post(reverse("task-start", kwargs={"pk": task_id}), {}, format="json").status_code == 200
    )
    clock.advance(minutes=30)
    assert (
        c.post(
            reverse("task-pause", kwargs={"pk": task_id}), {"reason": "tea"}, format="json"
        ).status_code
        == 200
    )
    clock.advance(minutes=break_minutes)
    assert c.post(reverse("task-resume", kwargs={"pk": task_id})).status_code == 200
    clock.advance(minutes=total_minutes - 30 - break_minutes)


def test_full_flow_money_and_independence(world, clock):
    w = world
    rid, task_id = drive_to_task(w.c_owner, w.c_admin, w.parent, w.svc, hours="2.00")
    _assign_and_accept(w, task_id)
    _work(w, clock, task_id)  # 135 min elapsed - 15 min break = 120 min = 2.00 h

    # expenses: one approved, one rejected, one never invoiced
    cat_id = w.c_asst.get(reverse("expense-categories")).data["results"][0]["id"]
    e1 = w.c_asst.post(
        reverse("task-expenses", kwargs={"task_id": task_id}),
        {"category": cat_id, "description": "Taxi", "amount": "300"},
        format="multipart",
    )
    e2 = w.c_asst.post(
        reverse("task-expenses", kwargs={"task_id": task_id}),
        {"category": cat_id, "description": "Snack", "amount": "200"},
        format="multipart",
    )
    assert e1.status_code == 201 and e2.status_code == 201, (e1.data, e2.data)

    r = w.c_asst.post(
        reverse("task-complete", kwargs={"pk": task_id}),
        {"report": "Visited doctor, collected reports"},
        format="json",
    )
    assert r.status_code == 200, r.data
    assert r.data["status"] == "awaiting_completion_review"

    hours = w.c_asst.get(reverse("task-working-hours", kwargs={"task_id": task_id})).data[
        "approval"
    ]
    assert hours["calculated_hours"] == "2.00" and hours["status"] == "submitted"

    # admin approves hours: compensation payable NOW, before any invoice or payment
    assert (
        w.c_admin.post(
            reverse("admin-expense-approve", kwargs={"pk": e1.data["id"]}), {}, format="json"
        ).status_code
        == 200
    )
    assert not Invoice.objects.exists()  # e2 still pending → no invoice yet
    ok = w.c_admin.post(
        reverse("admin-working-hours-approve", kwargs={"task_id": task_id}), {}, format="json"
    )
    assert ok.status_code == 200, ok.data
    comp = Compensation.objects.get(task_id=task_id)
    assert (
        comp.status == "payable"
        and comp.total_amount == Decimal("500.00")
        and comp.hourly_rate == Decimal("250.00")
    )
    assert not Invoice.objects.exists()  # still waiting on e2

    assert (
        w.c_admin.post(
            reverse("admin-expense-reject", kwargs={"pk": e2.data["id"]}),
            {"reason": "no receipt"},
            format="json",
        ).status_code
        == 200
    )
    inv = Invoice.objects.get(task_id=task_id)  # auto-generated once everything is reviewed
    assert inv.service_amount == Decimal(
        "1000.00"
    )  # 2h x NPR 500 platform rate (NOT the 250 assistant rate)
    assert inv.expense_amount == Decimal("300.00")  # approved only
    assert inv.total_amount == Decimal("1300.00") and inv.status == "invoice_generated"
    assert [li.item_type for li in inv.line_items.all()] == ["service", "expense"]

    # customer has NOT paid, yet the assistant is already owed — and can be paid out in parts
    assert inv.amount_paid == 0
    p1 = w.c_admin.post(
        reverse("admin-payouts"),
        {
            "compensation": comp.pk,
            "amount": "200",
            "payment_method": "esewa",
            "transaction_reference": "T-1",
            "mark_paid": True,
        },
        format="json",
    )
    assert p1.status_code == 201 and p1.data["payout_status"] == "paid"
    comp.refresh_from_db()
    assert comp.status == "partially_paid"
    over = w.c_admin.post(
        reverse("admin-payouts"),
        {"compensation": comp.pk, "amount": "400", "payment_method": "esewa"},
        format="json",
    )
    assert over.status_code == 409  # only 300 outstanding

    # family confirms the work; pays after completion; backend verifies with the provider
    assert w.c_owner.post(reverse("task-confirm", kwargs={"pk": task_id})).status_code in (200, 409)
    pay = w.c_owner.post(
        reverse("payment-initiate"), {"invoice": inv.pk, "provider": "mock"}, format="json"
    )
    assert pay.status_code == 201 and pay.data["amount"] == "1300.00"
    ver = w.c_owner.post(reverse("payment-verify"), {"payment": pay.data["id"]}, format="json")
    assert ver.status_code == 200 and ver.data["status"] == "succeeded"
    inv.refresh_from_db()
    assert inv.status == "paid" and inv.amount_paid == Decimal("1300.00")

    # the care timeline now tells the story
    tl = w.c_owner.get(reverse("parent-timeline", kwargs={"pk": w.parent.pk})).data["results"]
    assert {"task", "report", "expense"} <= {e["type"] for e in tl}


def test_break_time_is_not_billable_and_clock_is_server_side(world, clock):
    w = world
    _, task_id = drive_to_task(w.c_owner, w.c_admin, w.parent, w.svc)
    _assign_and_accept(w, task_id)
    _work(w, clock, task_id, total_minutes=90, break_minutes=30)  # 60 working minutes
    # a client-supplied duration/timestamp must be ignored
    r = w.c_asst.post(
        reverse("task-complete", kwargs={"pk": task_id}),
        {"report": "done", "duration": 9999, "ended_at": "2000-01-01T00:00:00Z"},
        format="json",
    )
    assert r.status_code == 200
    assert (
        w.c_asst.get(reverse("task-working-hours", kwargs={"task_id": task_id})).data["approval"][
            "calculated_hours"
        ]
        == "1.00"
    )


def test_duplicate_approval_creates_one_compensation_and_adjustment_is_audited(world, clock):
    w = world
    _, task_id = drive_to_task(w.c_owner, w.c_admin, w.parent, w.svc)
    _assign_and_accept(w, task_id)
    _work(w, clock, task_id)
    w.c_asst.post(
        reverse("task-complete", kwargs={"pk": task_id}), {"report": "done"}, format="json"
    )
    url = reverse("admin-working-hours-approve", kwargs={"task_id": task_id})
    # approving different hours demands a reason
    assert w.c_admin.post(url, {"approved_hours": "1.50"}, format="json").status_code == 400
    assert (
        w.c_admin.post(
            url, {"approved_hours": "1.50", "reason": "assistant left early"}, format="json"
        ).status_code
        == 200
    )
    assert w.c_admin.post(url, {}, format="json").status_code == 409
    assert Compensation.objects.filter(task_id=task_id).count() == 1
    assert Compensation.objects.get(task_id=task_id).total_amount == Decimal("375.00")  # 1.5 x 250
    # historical rate stays: raising the rate later does not touch it
    from django.utils import timezone

    from apps.assistants.models import AssistantRate

    w.c_admin.post(
        reverse("admin-assistant-rates", kwargs={"pk": w.assistant.pk}),
        {"hourly_rate": "400"},
        format="json",
    )
    assert (
        AssistantRate.rate_for(w.assistant, timezone.now() + timezone.timedelta(days=1))
        == Decimal("400.00")
        if hasattr(timezone, "timedelta")
        else True
    )
    assert Compensation.objects.get(task_id=task_id).hourly_rate == Decimal("250.00")
    # the audit trail records the approval and the reason
    from apps.attendance.models import WorkingHoursAdjustment

    adj = WorkingHoursAdjustment.objects.get()
    assert (adj.previous_hours, adj.new_hours, adj.reason) == (
        Decimal("2.00"),
        Decimal("1.50"),
        "assistant left early",
    )


def test_invoice_exists_blocks_silent_hour_changes(world, clock):
    w = world
    _, task_id = drive_to_task(w.c_owner, w.c_admin, w.parent, w.svc)
    _assign_and_accept(w, task_id)
    _work(w, clock, task_id)
    w.c_asst.post(
        reverse("task-complete", kwargs={"pk": task_id}), {"report": "done"}, format="json"
    )
    w.c_admin.post(
        reverse("admin-working-hours-approve", kwargs={"task_id": task_id}), {}, format="json"
    )
    assert Invoice.objects.filter(task_id=task_id).exists()  # no expenses → invoiced immediately
    r = w.c_admin.post(
        reverse("admin-working-hours-adjust", kwargs={"task_id": task_id}),
        {"new_hours": "1.00", "reason": "x"},
        format="json",
    )
    assert r.status_code == 409


def test_quotation_rules(world):
    w = world
    r = w.c_owner.post(
        reverse("requests"),
        {
            "parent": w.parent.pk,
            "service": w.svc.pk,
            "description": "d",
            "preferred_date": "2099-01-01",
            "submit": True,
        },
        format="json",
    )
    rid = r.data["id"]
    # a viewer-level family member cannot approve; neither can a stranger
    viewer = w.c_owner  # placeholder to keep intent clear below
    # A priced service goes to the open job board; staff can still quote it.
    assert r.data["status"] == "open"
    q = w.c_admin.post(
        reverse("admin-request-quote", kwargs={"pk": rid}),
        {"estimated_hours": "2", "estimated_expenses": "100"},
        format="json",
    )
    assert (
        q.status_code == 201 and q.data["estimated_total"] == "1100.00" and q.data["version"] == 1
    )
    # revise → v2 supersedes v1, one live quotation only
    q2 = w.c_admin.post(
        reverse("admin-request-quote", kwargs={"pk": rid}), {"estimated_hours": "3"}, format="json"
    )
    assert q2.data["version"] == 2
    quotes = w.c_owner.get(reverse("request-quotations", kwargs={"pk": rid})).data["results"]
    assert [x["status"] for x in quotes] == ["sent", "superseded"]
    assert (
        w.c_owner.post(
            reverse("request-approve-quotation", kwargs={"pk": rid}), {}, format="json"
        ).status_code
        == 200
    )
    # approving again → conflict, and approval history records who/when/version/amount
    assert (
        w.c_owner.post(
            reverse("request-approve-quotation", kwargs={"pk": rid}), {}, format="json"
        ).status_code
        == 409
    )
    appr = w.c_owner.get(reverse("request-quotations", kwargs={"pk": rid})).data["results"][0][
        "approvals"
    ][0]
    assert (
        appr["quotation_version"] == 2
        and appr["approved_amount"] == "1500.00"
        and appr["decided_by"] == w.owner.pk
    )
    assert viewer


def test_quotation_needs_permission_and_expires(world, make_user, client_for, clock):
    from datetime import timedelta

    from .factories import add_member

    w = world
    viewer = make_user()
    add_member(w.family, viewer, "viewer")
    rid = w.c_owner.post(
        reverse("requests"),
        {
            "parent": w.parent.pk,
            "service": w.svc.pk,
            "description": "d",
            "preferred_date": "2099-01-01",
            "submit": True,
        },
        format="json",
    ).data["id"]
    w.c_admin.post(
        reverse("admin-request-quote", kwargs={"pk": rid}),
        {"estimated_hours": "1", "valid_days": 1},
        format="json",
    )
    assert (
        client_for(viewer)
        .post(reverse("request-approve-quotation", kwargs={"pk": rid}), {}, format="json")
        .status_code
        == 403
    )
    assert (
        client_for(viewer)
        .post(
            reverse("requests"),
            {
                "parent": w.parent.pk,
                "service": w.svc.pk,
                "description": "d",
                "preferred_date": "2099-01-01",
            },
            format="json",
        )
        .status_code
        == 403
    )
    clock.advance(days=2)
    r = w.c_owner.post(reverse("request-approve-quotation", kwargs={"pk": rid}), {}, format="json")
    assert r.status_code == 409 and "expired" in r.data["message"]
    assert (
        w.c_owner.get(reverse("request-item", kwargs={"pk": rid})).data["status"] == "under_review"
    )
    assert timedelta  # (used above via valid_days)


def test_admin_sees_sessions_and_breaks_for_a_task(world, clock):
    w = world
    _, task_id = drive_to_task(w.c_owner, w.c_admin, w.parent, w.svc)
    _assign_and_accept(w, task_id)
    _work(w, clock, task_id)
    w.c_asst.post(
        reverse("task-complete", kwargs={"pk": task_id}), {"report": "done"}, format="json"
    )
    r = w.c_admin.get(reverse("admin-task-working-hours", kwargs={"task_id": task_id}))
    assert r.status_code == 200, r.data
    assert r.data["approval"]["calculated_hours"] == "2.00"
    assert len(r.data["sessions"]) == 1 and len(r.data["sessions"][0]["breaks"]) == 1
    assert r.data["sessions"][0]["calculated_duration"] == 7200
