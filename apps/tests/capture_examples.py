"""Docs generator, not part of the suite (filename does not match test_*.py).

    pytest apps/tests/capture_examples.py -p no:cacheprovider

Drives the main workflow through the real API and records each request/response
to docs/frontend/examples.json, which docs/frontend/API_EXAMPLES.md is rendered
from — so the documented shapes are the real ones.
"""

import json
import pathlib

import pytest
from django.urls import reverse

from .factories import request_payload

pytestmark = pytest.mark.django_db
OUT = pathlib.Path(__file__).resolve().parents[2] / "docs" / "frontend" / "examples.json"


class Rec:
    def __init__(self):
        self.items = []

    def call(self, key, title, client, method, url, body=None, fmt="json", who=""):
        kw = {"format": fmt} if body is not None else {}
        r = getattr(client, method)(url, *([body] if body is not None else []), **kw)
        data = getattr(r, "data", None)
        if r.headers.get("Content-Type", "").startswith("application/pdf"):
            data = "<PDF binary>"
        path = url if isinstance(url, str) else str(url)
        self.items.append(
            {
                "key": key,
                "title": title,
                "who": who,
                "method": method.upper(),
                "path": path,
                "request": body if fmt == "json" else (None if body is None else "<multipart>"),
                "status": r.status_code,
                "response": json.loads(json.dumps(data, default=str)),
            }
        )
        return r


def test_capture(world, make_user, client_for, clock, anon, staff_user):
    w, rec = world, Rec()
    R = rec.call
    # --- auth
    R(
        "auth_signup",
        "Sign up (customer)",
        anon,
        "post",
        reverse("auth-signup"),
        {
            "user_type": "customer",
            "full_name": "Asha Sharma",
            "phone_number": "9801234567",
            "email": "asha@example.com",
            "password": "Str0ngPass!9",
            "preferred_language": "ne",
        },
        who="public",
    )
    R(
        "auth_login",
        "Log in",
        anon,
        "post",
        reverse("auth-login"),
        {
            "identifier": w.owner.email,
            "password": "Passw0rd!x",
            "device_name": "Pixel 7",
            "platform": "android",
        },
        who="public",
    )
    R(
        "auth_login_bad",
        "Log in — wrong password (401)",
        anon,
        "post",
        reverse("auth-login"),
        {"identifier": w.owner.email, "password": "nope"},
        who="public",
    )
    R("auth_me", "Current user", w.c_owner, "get", reverse("auth-me"), who="any")
    R(
        "admin_me",
        "Current user (admin: permission codes)",
        w.c_admin,
        "get",
        reverse("auth-me"),
        who="admin",
    )
    # --- families
    R(
        "family_create",
        "Create family",
        w.c_owner,
        "post",
        reverse("families"),
        {"name": "Sharma Family"},
        who="customer",
    )
    R(
        "family_get",
        "Family detail (role + permissions)",
        w.c_owner,
        "get",
        reverse("family-item", kwargs={"pk": w.family.pk}),
        who="customer",
    )
    R(
        "family_catalog",
        "Permission catalog",
        w.c_owner,
        "get",
        reverse("family-permission-catalog"),
        who="customer",
    )
    R(
        "family_members",
        "Members (paginated list)",
        w.c_owner,
        "get",
        reverse("family-members", kwargs={"pk": w.family.pk}),
        who="customer",
    )
    inv = R(
        "invitation_create",
        "Invite a member",
        w.c_owner,
        "post",
        reverse("family-invitations", kwargs={"family_id": w.family.pk}),
        {
            "email": "sister@example.com",
            "role": "request_manager",
            "permissions": {"approve_quotations": True},
        },
        who="customer",
    )
    # --- parents
    R(
        "parent_create",
        "Register parent",
        w.c_owner,
        "post",
        reverse("parents"),
        {
            "family_id": w.family.pk,
            "full_name": "Father Sharma",
            "date_of_birth": "1950-04-12",
            "gender": "male",
            "phone_number": "+9779812345678",
            "address": "Baneshwor",
            "preferred_language": "ne",
        },
        who="customer",
    )
    R(
        "parent_get",
        "Parent detail",
        w.c_owner,
        "get",
        reverse("parent-item", kwargs={"pk": w.parent.pk}),
        who="customer",
    )
    R(
        "parent_access",
        "Give parent their own login",
        w.c_owner,
        "post",
        reverse("parent-access", kwargs={"pk": w.parent.pk}),
        {"phone_number": "9822222222", "can_request_services": True},
        who="customer",
    )
    # --- catalog & request
    R("services_list", "Service catalog", w.c_owner, "get", reverse("catalog-services"), who="any")
    R(
        "request_validation_error",
        "Create request — validation error (400)",
        w.c_owner,
        "post",
        reverse("requests"),
        {"parent": w.parent.pk},
        who="customer",
    )
    r = R(
        "request_create",
        "Create + submit request",
        w.c_owner,
        "post",
        reverse("requests"),
        {**request_payload(w.parent, w.svc), "submit": True},
        who="customer",
    )
    rid = r.data["id"]
    R(
        "quote",
        "Admin prepares + sends quotation",
        w.c_admin,
        "post",
        reverse("admin-request-quote", kwargs={"pk": rid}),
        {
            "estimated_hours": "2",
            "estimated_expenses": "300",
            "valid_days": 7,
            "conditions": "Cancellation 2h before",
        },
        who="admin",
    )
    R(
        "approve_quotation",
        "Approve quotation",
        w.c_owner,
        "post",
        reverse("request-approve-quotation", kwargs={"pk": rid}),
        {"comments": "Go ahead"},
        who="customer / parent",
    )
    R(
        "approve_again",
        "Approve again — conflict (409)",
        w.c_owner,
        "post",
        reverse("request-approve-quotation", kwargs={"pk": rid}),
        {},
        who="customer",
    )
    t = R(
        "convert",
        "Admin converts request to task",
        w.c_admin,
        "post",
        reverse("admin-request-convert", kwargs={"pk": rid}),
        {},
        who="admin",
    )
    tid = t.data["id"]
    R(
        "eligible",
        "Eligible assistants (bare array)",
        w.c_admin,
        "get",
        reverse("admin-task-eligible", kwargs={"pk": tid}),
        who="admin",
    )
    R(
        "assign",
        "Assign assistant",
        w.c_admin,
        "post",
        reverse("admin-task-assign", kwargs={"pk": tid}),
        {"assistant": w.assistant.pk, "note": "Closest to hospital"},
        who="admin",
    )
    R(
        "asst_task",
        "Assistant's task view (adds parent contact details)",
        w.c_asst,
        "get",
        reverse("assistant-task-item", kwargs={"pk": tid}),
        who="assistant",
    )
    R(
        "acknowledge",
        "Assistant accepts",
        w.c_asst,
        "post",
        reverse("assistant-task-acknowledge", kwargs={"pk": tid}),
        who="assistant",
    )
    R(
        "arrive",
        "Assistant arrives",
        w.c_asst,
        "post",
        reverse("task-arrive", kwargs={"pk": tid}),
        {"latitude": 27.7, "longitude": 85.32},
        who="assistant",
    )
    R(
        "start",
        "Start work",
        w.c_asst,
        "post",
        reverse("task-start", kwargs={"pk": tid}),
        {},
        who="assistant",
    )
    clock.advance(minutes=30)
    R(
        "pause",
        "Pause (break)",
        w.c_asst,
        "post",
        reverse("task-pause", kwargs={"pk": tid}),
        {"reason": "Tea"},
        who="assistant",
    )
    clock.advance(minutes=15)
    R(
        "resume",
        "Resume",
        w.c_asst,
        "post",
        reverse("task-resume", kwargs={"pk": tid}),
        who="assistant",
    )
    clock.advance(minutes=90)
    R(
        "start_again",
        "Start again — conflict (409)",
        w.c_asst,
        "post",
        reverse("task-start", kwargs={"pk": tid}),
        {},
        who="assistant",
    )
    cat = w.c_asst.get(reverse("expense-categories")).data["results"][0]["id"]
    e = R(
        "expense",
        "Submit expense",
        w.c_asst,
        "post",
        reverse("task-expenses", kwargs={"task_id": tid}),
        {"category": cat, "description": "Taxi", "amount": "300"},
        fmt="multipart",
        who="assistant",
    )
    R(
        "complete",
        "Complete (submits hours)",
        w.c_asst,
        "post",
        reverse("task-complete", kwargs={"pk": tid}),
        {"report": "Saw the doctor; collected reports."},
        who="assistant",
    )
    R(
        "hours",
        "Working hours + live estimate",
        w.c_asst,
        "get",
        reverse("task-working-hours", kwargs={"task_id": tid}),
        who="assistant / family",
    )
    R(
        "hours_dashboard",
        "Admin: sessions + approval",
        w.c_admin,
        "get",
        reverse("admin-task-working-hours", kwargs={"task_id": tid}),
        who="admin",
    )
    R(
        "expense_approve",
        "Admin approves expense",
        w.c_admin,
        "post",
        reverse("admin-expense-approve", kwargs={"pk": e.data["id"]}),
        {},
        who="admin",
    )
    R(
        "hours_approve",
        "Admin approves hours (creates compensation + invoice)",
        w.c_admin,
        "post",
        reverse("admin-working-hours-approve", kwargs={"task_id": tid}),
        {},
        who="admin",
    )
    R(
        "task_family",
        "Task — family view",
        w.c_owner,
        "get",
        reverse("task-detail", kwargs={"pk": tid}),
        who="customer / parent",
    )
    R(
        "events",
        "Task event history",
        w.c_owner,
        "get",
        reverse("task-events", kwargs={"pk": tid}),
        who="customer / parent",
    )
    R(
        "earnings",
        "Assistant earnings summary",
        w.c_asst,
        "get",
        reverse("assistant-earnings"),
        who="assistant",
    )
    R(
        "compensations",
        "Assistant compensations",
        w.c_asst,
        "get",
        reverse("assistant-compensations"),
        who="assistant",
    )
    inv_r = R(
        "invoices", "Invoices (paginated)", w.c_owner, "get", reverse("invoices"), who="customer"
    )
    iid = inv_r.data["results"][0]["id"]
    R(
        "invoice_pdf",
        "Invoice PDF",
        w.c_owner,
        "get",
        reverse("invoice-download", kwargs={"pk": iid}),
        who="customer",
    )
    R(
        "providers",
        "Payment providers (bare array)",
        w.c_owner,
        "get",
        reverse("payment-providers"),
        who="customer",
    )
    R(
        "bank_initiate",
        "Initiate bank transfer (manual — stays pending until finance confirms)",
        w.c_owner,
        "post",
        reverse("payment-initiate"),
        {"invoice": iid, "provider": "bank_transfer", "amount": "100"},
        who="customer",
    )
    p = R(
        "pay_initiate",
        "Initiate payment",
        w.c_owner,
        "post",
        reverse("payment-initiate"),
        {"invoice": iid, "provider": "mock", "amount": "500", "idempotency_key": "6f1c2a9e-pay-1"},
        who="customer",
    )
    R(
        "pay_verify",
        "Verify payment (server asks provider)",
        w.c_owner,
        "post",
        reverse("payment-verify"),
        {"payment": p.data["id"]},
        who="customer",
    )
    R(
        "timeline",
        "Care timeline",
        w.c_owner,
        "get",
        reverse("parent-timeline", kwargs={"pk": w.parent.pk}),
        who="customer / parent",
    )
    R(
        "review",
        "Review the assistant",
        w.c_owner,
        "post",
        reverse("task-reviews", kwargs={"task_id": tid}),
        {"rating": 5, "punctuality": 5, "feedback": "Very kind"},
        who="customer",
    )
    R(
        "notifications",
        "Notifications (+unread_count)",
        w.c_asst,
        "get",
        reverse("notifications"),
        who="any",
    )
    R(
        "emergency",
        "Report emergency (response carries disclaimer)",
        w.c_owner,
        "post",
        reverse("emergencies"),
        {
            "parent": w.parent.pk,
            "category": "medical_emergency",
            "description": "Fell in the bathroom",
            "latitude": 27.7,
            "longitude": 85.3,
        },
        who="customer / parent / assistant",
    )
    R(
        "ticket",
        "Create support ticket",
        w.c_owner,
        "post",
        reverse("support-tickets"),
        {
            "category": "payment",
            "subject": "Question about charge",
            "description": "Why NPR 1,600?",
        },
        who="any",
    )
    viewer = make_user()
    from .factories import add_member

    add_member(w.family, viewer, "viewer")
    R(
        "forbidden",
        "Viewer tries an action they lack (403)",
        client_for(viewer),
        "post",
        reverse("requests"),
        {
            "parent": w.parent.pk,
            "service": w.svc.pk,
            "description": "x",
            "preferred_date": "2099-01-01",
        },
        who="any",
    )
    R(
        "not_found",
        "Another family's parent (404)",
        client_for(make_user()),
        "get",
        reverse("parent-item", kwargs={"pk": w.parent.pk}),
        who="any",
    )
    R(
        "admin_dashboard",
        "Admin dashboard KPIs",
        w.c_admin,
        "get",
        reverse("admin-dashboard"),
        who="admin",
    )
    R(
        "report",
        "Admin report (generic table)",
        w.c_admin,
        "get",
        reverse("admin-report", kwargs={"name": "revenue-by-service"}),
        who="admin",
    )
    R(
        "payouts",
        "Admin records payout",
        w.c_admin,
        "post",
        reverse("admin-payouts"),
        {
            "compensation": w.c_admin.get(reverse("admin-compensations")).data["results"][0]["id"],
            "amount": "200",
            "payment_method": "esewa",
            "transaction_reference": "ESW-1",
            "mark_paid": True,
        },
        who="admin",
    )
    R("audit", "Audit log", w.c_admin, "get", reverse("admin-audit-logs"), who="admin")

    def scrub(o):
        if isinstance(o, dict):
            return {k: ("<jwt>" if k in ("access", "refresh") else scrub(v)) for k, v in o.items()}
        return [scrub(x) for x in o] if isinstance(o, list) else o

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(scrub(rec.items), indent=2, ensure_ascii=False))
    assert inv.status_code == 201
