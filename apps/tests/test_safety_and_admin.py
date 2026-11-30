import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.emergencies.models import EMERGENCY_DISCLAIMER, EmergencyIncident

from .factories import drive_to_task

pytestmark = pytest.mark.django_db


def test_emergency_report_flow_and_disclaimer(world, make_user, client_for, anon):
    w = world
    r = w.c_owner.post(
        reverse("emergencies"),
        {
            "parent": w.parent.pk,
            "category": "medical_emergency",
            "description": "Fell down",
            "latitude": 27.7,
            "longitude": 85.3,
        },
        format="json",
    )
    assert r.status_code == 201, r.data
    assert r.data["disclaimer"] == EMERGENCY_DISCLAIMER and "24/7" in EMERGENCY_DISCLAIMER
    assert w.c_owner.get(reverse("emergency-disclaimer")).data["disclaimer"] == EMERGENCY_DISCLAIMER
    iid = r.data["id"]
    queue = w.c_admin.get(reverse("admin-emergencies"), {"open": "true"}).data["results"]
    assert [i["id"] for i in queue] == [iid]
    assert (
        w.c_admin.post(
            reverse("admin-emergency-actions", kwargs={"pk": iid}),
            {"action_type": "contacted_family", "description": "called son"},
            format="json",
        ).status_code
        == 201
    )
    assert (
        w.c_admin.post(
            reverse("admin-emergency-actions", kwargs={"pk": iid}),
            {"action_type": "resolved", "description": "hospitalised"},
            format="json",
        ).status_code
        == 201
    )
    assert EmergencyIncident.objects.get().status == "resolved"
    assert AuditLog.objects.filter(action="emergency.action").count() == 2
    assert (
        client_for(make_user())
        .post(
            reverse("emergencies"),
            {"parent": w.parent.pk, "category": "other_urgent", "description": "x"},
            format="json",
        )
        .status_code
        == 404
    )
    assert anon.get(reverse("emergencies")).status_code == 401


def test_support_ticket_roundtrip_hides_internal_notes(world, staff_user, client_for):
    w = world
    t = w.c_owner.post(
        reverse("support-tickets"),
        {"category": "payment", "subject": "Charge?", "description": "Why NPR 1300"},
        format="json",
    )
    assert t.status_code == 201
    tid = t.data["id"]
    agent = client_for(staff_user("manage_support"))
    agent.post(
        reverse("admin-support-ticket-messages", kwargs={"pk": tid}),
        {"message": "checking", "internal": True},
        format="json",
    )
    agent.post(
        reverse("admin-support-ticket-messages", kwargs={"pk": tid}),
        {"message": "It includes taxi"},
        format="json",
    )
    mine = w.c_owner.get(reverse("support-ticket-item", kwargs={"pk": tid})).data
    assert [m["message"] for m in mine["messages"]] == ["Why NPR 1300", "It includes taxi"]
    assert (
        agent.patch(
            reverse("admin-support-ticket-item", kwargs={"pk": tid}),
            {"status": "resolved", "assign_to_me": True},
            format="json",
        ).status_code
        == 200
    )
    assert (
        client_for(w.assistant.user)
        .get(reverse("support-ticket-item", kwargs={"pk": tid}))
        .status_code
        == 404
    )


def test_review_only_after_completion_and_once(world, clock):
    from .test_service_workflow import _assign_and_accept, _work

    w = world
    _, task_id = drive_to_task(w.c_owner, w.c_admin, w.parent, w.svc)
    body = {"rating": 5, "feedback": "kind"}
    assert (
        w.c_owner.post(
            reverse("task-reviews", kwargs={"task_id": task_id}), body, format="json"
        ).status_code
        == 409
    )
    _assign_and_accept(w, task_id)
    _work(w, clock, task_id)
    w.c_asst.post(
        reverse("task-complete", kwargs={"pk": task_id}), {"report": "done"}, format="json"
    )
    w.c_admin.post(
        reverse("admin-working-hours-approve", kwargs={"task_id": task_id}), {}, format="json"
    )
    assert (
        w.c_owner.post(
            reverse("task-reviews", kwargs={"task_id": task_id}), body, format="json"
        ).status_code
        == 201
    )
    assert (
        w.c_owner.post(
            reverse("task-reviews", kwargs={"task_id": task_id}), body, format="json"
        ).status_code
        == 409
    )
    c = w.c_owner.post(
        reverse("task-complaints", kwargs={"task_id": task_id}),
        {"category": "billing", "description": "hours wrong", "is_dispute": True},
        format="json",
    )
    assert c.status_code == 201
    assert (
        w.c_owner.get(reverse("task-detail", kwargs={"pk": task_id})).data["status"] == "disputed"
    )


def test_assistant_verification_workflow(make_user, client_for, staff_user, world, tmp_path):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.assistants.models import Assistant

    cat, area = world.cat, world.area
    user = make_user("assistant", name="Newcomer")
    c, officer = client_for(user), client_for(staff_user("manage_assistants"))
    assert c.post(reverse("assistant-register")).status_code == 201
    assert c.post(reverse("assistant-submit")).status_code == 400  # incomplete profile
    assert (
        c.patch(
            reverse("assistant-profile"),
            {
                "address": "Patan",
                "service_areas": [area.pk],
                "skills": [{"category": cat.pk, "proficiency_level": 4}],
                "qualifications": "Nursing aide certificate, 3 years caring for elderly",
                "specialties": "Hospital visits, elderly care",
                "emergency_contact_name": "Mum",
                "emergency_contact_phone": "+9779800000000",
            },
            format="json",
        ).status_code
        == 200
    )
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    # a fake document is rejected on content, not on file name
    bad = c.post(
        reverse("assistant-documents"),
        {
            "document_type": "citizenship",
            "file": SimpleUploadedFile("id.jpg", b"not an image at all"),
        },
        format="multipart",
    )
    assert bad.status_code == 400
    ok = c.post(
        reverse("assistant-documents"),
        {
            "document_type": "citizenship",
            "file": SimpleUploadedFile("id.png", png, content_type="image/png"),
        },
        format="multipart",
    )
    assert ok.status_code == 201 and "file" not in ok.data
    a = Assistant.objects.get(user=user)
    a.profile_photo = "assistants/photos/x.jpg"
    a.save()
    assert c.post(reverse("assistant-submit")).status_code == 200
    aid = a.pk
    # cannot verify with an unreviewed document
    assert (
        officer.post(
            reverse("admin-assistant-verify", kwargs={"pk": aid}),
            {"decision": "verified"},
            format="json",
        ).status_code
        == 409
    )
    doc_id = ok.data["id"]
    assert (
        officer.post(
            reverse("admin-assistant-doc-review", kwargs={"pk": aid, "doc_id": doc_id}),
            {"status": "approved"},
            format="json",
        ).status_code
        == 200
    )
    assert (
        officer.post(
            reverse("admin-assistant-verify", kwargs={"pk": aid}),
            {"decision": "rejected"},
            format="json",
        ).status_code
        == 400
    )  # note required
    assert (
        officer.post(
            reverse("admin-assistant-verify", kwargs={"pk": aid}),
            {"decision": "verified"},
            format="json",
        ).status_code
        == 200
    )
    assert Assistant.objects.get(pk=aid).verification_status == "verified"
    assert (
        officer.get(
            reverse("admin-assistant-doc-url", kwargs={"pk": aid, "doc_id": doc_id})
        ).status_code
        == 200
    )
    assert AuditLog.objects.filter(action="assistant.document_accessed").exists()
    # only verified assistants may change availability; system-owned statuses are refused
    assert (
        c.patch(
            reverse("assistant-availability"), {"status": "available"}, format="json"
        ).status_code
        == 200
    )
    assert (
        c.patch(
            reverse("assistant-availability"), {"status": "assigned"}, format="json"
        ).status_code
        == 400
    )
    # the officer role cannot see money configuration
    assert officer.get(reverse("admin-assistant-rates", kwargs={"pk": aid})).status_code == 403


def test_audit_log_is_immutable(world):
    from common.exceptions import OperationNotAllowedException

    world.c_owner.post(
        reverse("requests"),
        {
            "parent": world.parent.pk,
            "service": world.svc.pk,
            "description": "d",
            "preferred_date": "2099-01-01",
        },
        format="json",
    )
    row = AuditLog.objects.first()
    row.action = "tampered"
    with pytest.raises(OperationNotAllowedException):
        row.save()
    with pytest.raises(OperationNotAllowedException):
        row.delete()


def test_dashboard_and_reports_exports(world):
    w = world
    kpis = w.c_admin.get(reverse("admin-dashboard")).data
    for key in (
        "total_customers",
        "pending_service_requests",
        "open_job_requests",
        "open_emergency_incidents",
        "assistant_compensation_payable",
    ):
        assert key in kpis
    for fmt in ("json", "csv", "xlsx", "pdf"):
        r = w.c_admin.get(
            reverse("admin-report", kwargs={"name": "service-demand"}), {"export": fmt}
        )
        assert r.status_code == 200, fmt
    assert w.c_admin.get(reverse("admin-report", kwargs={"name": "nope"})).status_code == 404
    assert w.c_owner.get(reverse("admin-reports")).status_code == 403


def test_pricing_is_versioned_and_separate(world):
    w = world
    r = w.c_admin.post(
        reverse("admin-service-rates", kwargs={"service_id": w.svc.pk}),
        {"hourly_rate": "650"},
        format="json",
    )
    assert r.status_code == 201
    rates = w.c_admin.get(reverse("admin-service-rates", kwargs={"service_id": w.svc.pk})).data[
        "results"
    ]
    assert (
        len(rates) == 2 and rates[1]["effective_until"] is not None
    )  # old rate closed, not overwritten
    assert (
        w.c_admin.get(reverse("catalog-service", kwargs={"pk": w.svc.pk})).data[
            "current_hourly_rate"
        ]
        == "650.00"
    )
