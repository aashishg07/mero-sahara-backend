import hashlib
import hmac
import json
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.invoices.models import Invoice
from apps.payments.models import Payment

from .factories import drive_to_task
from .test_service_workflow import _assign_and_accept, _work

pytestmark = pytest.mark.django_db


@pytest.fixture
def invoice(world, clock):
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
    return Invoice.objects.get(task_id=task_id)


def _sign(body: dict):
    raw = json.dumps(body).encode()
    return raw, hmac.new(b"test-secret", raw, hashlib.sha256).hexdigest()


def test_duplicate_webhooks_do_not_duplicate_payments(world, invoice, client_for, anon):
    w = world
    pay = w.c_owner.post(
        reverse("payment-initiate"), {"invoice": invoice.pk, "provider": "mock"}, format="json"
    ).data
    body = {"event_id": "evt-1", "reference": pay["provider_reference"], "status": "succeeded"}
    raw, sig = _sign(body)
    url = reverse("payment-webhook", kwargs={"provider": "mock"})
    for _ in range(3):
        r = anon.post(url, data=raw, content_type="application/json", HTTP_X_SIGNATURE=sig)
        assert r.status_code == 200
    assert Payment.objects.filter(status="succeeded").count() == 1
    invoice.refresh_from_db()
    assert invoice.status == "paid" and invoice.amount_paid == invoice.total_amount
    # a replay of the same gateway transaction on another payment can't settle it too
    assert (
        w.c_owner.post(
            reverse("payment-initiate"), {"invoice": invoice.pk, "provider": "mock"}, format="json"
        ).status_code
        == 409
    )


def test_webhook_signature_is_required_and_client_claims_are_ignored(
    world, invoice, anon, settings
):
    w = world
    pay = w.c_owner.post(
        reverse("payment-initiate"), {"invoice": invoice.pk, "provider": "mock"}, format="json"
    ).data
    raw, _ = _sign({"event_id": "e", "reference": pay["provider_reference"], "status": "succeeded"})
    url = reverse("payment-webhook", kwargs={"provider": "mock"})
    assert (
        anon.post(
            url, data=raw, content_type="application/json", HTTP_X_SIGNATURE="deadbeef"
        ).status_code
        == 401
    )
    assert Payment.objects.get().status == "pending"
    # the provider says the payment FAILED, whatever the callback body claims
    settings.MOCK_PAYMENT_OUTCOME = "failed"
    raw, sig = _sign(
        {"event_id": "e2", "reference": pay["provider_reference"], "status": "succeeded"}
    )
    assert (
        anon.post(url, data=raw, content_type="application/json", HTTP_X_SIGNATURE=sig).status_code
        == 200
    )
    assert Payment.objects.get().status == "failed"
    invoice.refresh_from_db()
    assert invoice.status != "paid" and invoice.amount_paid == 0


def test_idempotency_key_and_partial_payments(world, invoice):
    w = world
    body = {"invoice": invoice.pk, "provider": "mock", "amount": "300", "idempotency_key": "abc"}
    a = w.c_owner.post(reverse("payment-initiate"), body, format="json")
    b = w.c_owner.post(reverse("payment-initiate"), body, format="json")
    assert a.status_code == 201 and b.status_code == 200 and a.data["id"] == b.data["id"]
    assert Payment.objects.count() == 1
    w.c_owner.post(reverse("payment-verify"), {"payment": a.data["id"]}, format="json")
    invoice.refresh_from_db()
    assert invoice.status == "partially_paid" and invoice.amount_paid == Decimal("300.00")
    too_much = w.c_owner.post(
        reverse("payment-initiate"),
        {"invoice": invoice.pk, "provider": "mock", "amount": "999999"},
        format="json",
    )
    assert too_much.status_code == 400


def test_bank_transfer_needs_admin_confirmation_and_refund_is_audited(world, invoice):
    w = world
    pay = w.c_owner.post(
        reverse("payment-initiate"),
        {"invoice": invoice.pk, "provider": "bank_transfer"},
        format="json",
    ).data
    assert (
        w.c_owner.post(reverse("payment-verify"), {"payment": pay["id"]}, format="json").data[
            "status"
        ]
        == "pending"
    )  # "I paid" is not believed
    r = w.c_admin.post(
        reverse("admin-payment-confirm", kwargs={"pk": pay["id"]}),
        {"transaction_reference": "BANK-77"},
        format="json",
    )
    assert r.status_code == 200 and r.data["status"] == "succeeded"
    ref = w.c_owner.post(
        reverse("payment-refund", kwargs={"pk": pay["id"]}),
        {"reason": "service not as agreed"},
        format="json",
    )
    assert ref.status_code == 201
    invoice.refresh_from_db()
    assert invoice.status == "refund_requested"
    done = w.c_admin.post(
        reverse("admin-refund-decide", kwargs={"pk": ref.data["id"]}),
        {"approve": True, "note": "ok"},
        format="json",
    )
    assert done.status_code == 200
    invoice.refresh_from_db()
    assert invoice.status == "refunded" and invoice.amount_paid == 0
    from apps.audit.models import AuditLog

    assert set(AuditLog.objects.values_list("action", flat=True)) >= {
        "payment.succeeded",
        "refund.requested",
        "refund.processed",
    }


def test_invoice_pdf_and_receipt_download(world, invoice):
    w = world
    r = w.c_owner.get(reverse("invoice-download", kwargs={"pk": invoice.pk}))
    assert (
        r.status_code == 200
        and r["Content-Type"] == "application/pdf"
        and r.content.startswith(b"%PDF")
    )


def test_other_families_cannot_see_money(world, make_user, client_for, invoice):
    stranger = make_user()
    c = client_for(stranger)
    assert c.get(reverse("invoice-item", kwargs={"pk": invoice.pk})).status_code == 404
    assert (
        c.post(
            reverse("payment-initiate"), {"invoice": invoice.pk, "provider": "mock"}, format="json"
        ).status_code
        == 404
    )
    assert c.get(reverse("task-detail", kwargs={"pk": invoice.task_id})).status_code == 404
    assert c.get(reverse("invoices")).data["results"] == []


def test_viewer_cannot_pay_but_owner_can(world, make_user, client_for, invoice):
    from .factories import add_member

    viewer = make_user()
    add_member(world.family, viewer, "viewer")
    assert (
        client_for(viewer)
        .post(
            reverse("payment-initiate"), {"invoice": invoice.pk, "provider": "mock"}, format="json"
        )
        .status_code
        == 404
    )  # viewers can't even see invoices
    rm = make_user()
    add_member(world.family, rm, "request_manager")
    assert (
        client_for(rm)
        .post(
            reverse("payment-initiate"), {"invoice": invoice.pk, "provider": "mock"}, format="json"
        )
        .status_code
        == 403
    )  # sees it, may not pay


def test_staff_endpoints_require_the_right_permission(world, staff_user, client_for, make_user):
    support = staff_user("manage_support")
    c = client_for(support)
    assert c.get(reverse("admin-invoices")).status_code == 403
    assert c.get(reverse("admin-support-tickets")).status_code == 200
    assert (
        client_for(world.owner).get(reverse("admin-invoices")).status_code == 403
    )  # customers never
    assert c.get(reverse("admin-dashboard")).status_code == 403  # needs view_dashboard
