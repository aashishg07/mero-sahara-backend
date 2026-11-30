"""Open job board: family-priced requests that matching assistants take (or
ask up to max_counter_offer_percent more for)."""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.assistants.models import Assistant
from apps.invoices.models import Invoice
from apps.service_requests.models import RequestOffer, ServiceRequest
from apps.services.models import Service, ServiceCategory
from apps.tasks.models import Task

from .factories import make_assistant, request_payload

pytestmark = pytest.mark.django_db


def _open(w, **kw):
    r = w.c_owner.post(
        reverse("requests"), request_payload(w.parent, w.svc, submit=True, **kw), format="json"
    )
    assert r.status_code == 201, r.data
    return r.data


def test_estimate_is_rate_times_duration(world):
    r = world.c_owner.get(reverse("request-estimate"), {"service": world.svc.pk, "minutes": 90})
    assert r.status_code == 200, r.data
    assert r.data["suggested_amount"] == Decimal("750.00")  # 500/h × 1.5 h
    assert r.data["max_counter_offer_percent"] == Decimal("10.00")


def test_submit_opens_with_suggested_price_and_matching_assistant_sees_it(world):
    req = _open(world)
    assert req["status"] == "open"
    assert req["suggested_amount"] == "1000.00"  # 500/h × 2 h
    assert req["offered_amount"] == "1000.00"

    jobs = world.c_asst.get(reverse("assistant-open-requests"))
    assert jobs.status_code == 200, jobs.data
    assert [j["id"] for j in jobs.data["results"]] == [req["id"]]
    job = jobs.data["results"][0]
    assert job["max_counter_amount"] == "1100.00"
    assert "parent" not in job  # the board shows the work, not the family


def test_family_offer_overrides_suggestion(world):
    req = _open(world, offered_amount="800")
    assert req["offered_amount"] == "800.00"
    assert req["suggested_amount"] == "1000.00"


def test_unskilled_assistant_does_not_see_job(world, make_user, client_for):
    other_cat = ServiceCategory.objects.create(name="Shopping")
    other = make_assistant(make_user, other_cat, world.area, name="Other Skill")
    req = _open(world)
    c = client_for(other.user)
    assert c.get(reverse("assistant-open-requests")).data["results"] == []
    assert c.get(reverse("assistant-open-request", kwargs={"pk": req["id"]})).status_code == 404


def test_unverified_assistant_sees_nothing(world, make_user, client_for):
    a = make_assistant(make_user, world.cat, world.area, verified=False, name="New")
    _open(world)
    assert client_for(a.user).get(reverse("assistant-open-requests")).data["results"] == []


def test_accept_creates_accepted_task_at_agreed_price(world):
    req = _open(world, offered_amount="900")
    r = world.c_asst.post(reverse("assistant-open-accept", kwargs={"pk": req["id"]}))
    assert r.status_code == 200, r.data
    task = Task.objects.get(pk=r.data["task_id"])
    assert task.status == "accepted"
    assert task.assistant_id == world.assistant.pk
    # 900 over 2 h → 450/h, which the invoice multiplies by approved hours
    assert task.hourly_service_rate == Decimal("450.00")
    sr = ServiceRequest.objects.get(pk=req["id"])
    assert sr.status == "converted_to_task"
    assert sr.agreed_amount == Decimal("900.00")
    assert sr.quotations.get(status="approved").estimated_service_amount == Decimal("900.00")
    # the job leaves the board
    assert world.c_asst.get(reverse("assistant-open-requests")).data["results"] == []


def test_second_assistant_gets_409_after_job_taken(world, make_user, client_for):
    b = make_assistant(make_user, world.cat, world.area, name="Second")
    req = _open(world)
    assert (
        world.c_asst.post(reverse("assistant-open-accept", kwargs={"pk": req["id"]})).status_code
        == 200
    )
    r = client_for(b.user).post(reverse("assistant-open-accept", kwargs={"pk": req["id"]}))
    assert r.status_code == 404  # no longer on their board


def test_counter_offer_capped_at_ten_percent(world):
    req = _open(world, offered_amount="1000")
    url = reverse("assistant-open-counter", kwargs={"pk": req["id"]})
    assert world.c_asst.post(url, {"amount": "1101"}, format="json").status_code == 400
    assert world.c_asst.post(url, {"amount": "1000"}, format="json").status_code == 400
    r = world.c_asst.post(url, {"amount": "1100"}, format="json")
    assert r.status_code == 200, r.data
    assert r.data["my_offer"]["amount"] == "1100.00"
    # asking again replaces the pending one
    assert world.c_asst.post(url, {"amount": "1050"}, format="json").status_code == 200
    assert RequestOffer.objects.filter(status="pending").count() == 1


def test_family_accepts_counter_and_others_expire(world, make_user, client_for):
    b = make_assistant(make_user, world.cat, world.area, name="Second")
    req = _open(world, offered_amount="1000")
    world.c_asst.post(
        reverse("assistant-open-counter", kwargs={"pk": req["id"]}),
        {"amount": "1080"},
        format="json",
    )
    client_for(b.user).post(
        reverse("assistant-open-counter", kwargs={"pk": req["id"]}),
        {"amount": "1100"},
        format="json",
    )
    mine = RequestOffer.objects.get(assistant=world.assistant)

    detail = world.c_owner.get(reverse("request-item", kwargs={"pk": req["id"]})).data
    assert {o["amount"] for o in detail["offers"]} == {"1080.00", "1100.00"}

    r = world.c_owner.post(
        reverse("request-offer-accept", kwargs={"pk": req["id"], "offer_id": mine.pk})
    )
    assert r.status_code == 200, r.data
    assert r.data["status"] == "converted_to_task"
    assert r.data["agreed_amount"] == "1080.00"
    task = Task.objects.get(request_id=req["id"])
    assert task.assistant_id == world.assistant.pk and task.status == "accepted"
    assert RequestOffer.objects.get(assistant=b).status == "expired"


def test_family_declines_counter_job_stays_open(world):
    req = _open(world)
    world.c_asst.post(
        reverse("assistant-open-counter", kwargs={"pk": req["id"]}),
        {"amount": "1050"},
        format="json",
    )
    offer = RequestOffer.objects.get()
    r = world.c_owner.post(
        reverse("request-offer-decline", kwargs={"pk": req["id"], "offer_id": offer.pk}),
        {"reason": "budget"},
        format="json",
    )
    assert r.status_code == 200, r.data
    assert r.data["status"] == "open"
    offer.refresh_from_db()
    assert offer.status == "declined"
    # the assistant can still take the original price
    assert (
        world.c_asst.post(reverse("assistant-open-accept", kwargs={"pk": req["id"]})).status_code
        == 200
    )


def test_family_can_raise_offer_while_open(world):
    req = _open(world, offered_amount="700")
    r = world.c_owner.post(
        reverse("request-change-offer", kwargs={"pk": req["id"]}), {"amount": "950"}, format="json"
    )
    assert r.status_code == 200, r.data
    assert r.data["offered_amount"] == "950.00"


def test_staff_review_pulls_job_off_board(world):
    req = _open(world)
    world.c_asst.post(
        reverse("assistant-open-counter", kwargs={"pk": req["id"]}),
        {"amount": "1050"},
        format="json",
    )
    r = world.c_admin.post(reverse("admin-request-review", kwargs={"pk": req["id"]}))
    assert r.status_code == 200, r.data
    assert r.data["status"] == "under_review"
    assert RequestOffer.objects.get().status == "expired"
    assert world.c_asst.get(reverse("assistant-open-requests")).data["results"] == []


def test_no_rate_and_no_offer_goes_to_staff(world):
    svc = Service.objects.create(category=world.cat, name="Unpriced", minimum_duration_minutes=60)
    r = world.c_owner.post(
        reverse("requests"), request_payload(world.parent, svc, submit=True), format="json"
    )
    assert r.status_code == 201, r.data
    assert r.data["status"] == "submitted"
    assert r.data["offered_amount"] is None


def test_unpriced_service_opens_with_family_offer(world):
    svc = Service.objects.create(category=world.cat, name="Unpriced", minimum_duration_minutes=60)
    r = world.c_owner.post(
        reverse("requests"),
        request_payload(world.parent, svc, submit=True, offered_amount="600"),
        format="json",
    )
    assert r.status_code == 201, r.data
    assert r.data["status"] == "open" and r.data["suggested_amount"] is None


def test_suspended_assistant_cannot_take(world):
    req = _open(world)
    Assistant.objects.filter(pk=world.assistant.pk).update(availability_status="suspended")
    assert (
        world.c_asst.post(reverse("assistant-open-accept", kwargs={"pk": req["id"]})).status_code
        == 404
    )


def test_open_job_invoice_bills_agreed_price(world, clock):
    """Taken at 900 for 2 h; working exactly 2 h invoices 900 (+0% tax)."""
    req = _open(world, offered_amount="900")
    task_id = world.c_asst.post(reverse("assistant-open-accept", kwargs={"pk": req["id"]})).data[
        "task_id"
    ]
    c = world.c_asst
    assert (
        c.post(
            reverse("task-arrive", kwargs={"pk": task_id}),
            {"latitude": 27.7, "longitude": 85.3},
            format="json",
        ).status_code
        == 200
    )
    assert (
        c.post(reverse("task-start", kwargs={"pk": task_id}), {}, format="json").status_code == 200
    )
    clock.advance(minutes=120)
    assert (
        c.post(
            reverse("task-complete", kwargs={"pk": task_id}), {"report": "done"}, format="json"
        ).status_code
        == 200
    )
    r = world.c_admin.post(
        reverse("admin-working-hours-approve", kwargs={"task_id": task_id}), {}, format="json"
    )
    assert r.status_code == 200, r.data
    inv = Invoice.objects.get(task_id=task_id)
    assert inv.service_amount == Decimal("900.00")
