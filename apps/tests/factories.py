"""Scenario builders shared by the domain tests. They go through the public API
wherever the flow itself is under test, and straight to the ORM only for
fixtures (accounts, rates) that exist outside the flow."""

from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from apps.assistants.models import Assistant, AssistantRate, AssistantSkill
from apps.expenses.models import ExpenseCategory
from apps.families.models import Family, FamilyMembership
from apps.parents.models import Parent, ParentFamily
from apps.services.models import PlatformConfig, Service, ServiceArea, ServiceCategory, ServiceRate

ALL_STAFF = [
    "view_dashboard",
    "manage_customers",
    "manage_assistants",
    "manage_services",
    "manage_pricing",
    "manage_assistant_rates",
    "manage_requests",
    "manage_tasks",
    "manage_attendance",
    "manage_expenses",
    "manage_compensation",
    "manage_payouts",
    "manage_invoices",
    "manage_payments",
    "manage_refunds",
    "manage_support",
    "manage_emergencies",
    "manage_reviews",
    "view_reports",
    "manage_staff",
    "view_audit_logs",
    "manage_settings",
]


def make_catalog(rate="500.00"):
    PlatformConfig.get()
    cat = ServiceCategory.objects.create(name="Hospital", sort_order=1)
    svc = Service.objects.create(category=cat, name="Hospital visit", minimum_duration_minutes=60)
    ServiceRate.objects.create(
        service=svc, hourly_rate=Decimal(rate), effective_from=timezone.now() - timedelta(days=30)
    )
    area = ServiceArea.objects.create(name="Kathmandu")
    ExpenseCategory.objects.create(name="Transportation")
    return cat, svc, area


def make_family(make_user, name="Sharma"):
    owner = make_user("customer", name="Owner Sharma")
    family = Family.objects.create(name=name, owner=owner)
    FamilyMembership.objects.create(family=family, user=owner, role="owner")
    parent = Parent.objects.create(
        full_name="Mother Sharma",
        phone_number="+9779811111111",
        address="Baneshwor",
        created_by=owner,
    )
    ParentFamily.objects.create(parent=parent, family=family, relationship="mother")
    return owner, family, parent


def add_member(family, user, role):
    return FamilyMembership.objects.create(family=family, user=user, role=role)


def make_assistant(make_user, cat, area, rate="250.00", verified=True, name="Asha Helper"):
    user = make_user("assistant", name=name)
    a = Assistant.objects.create(
        user=user,
        verification_status="verified" if verified else "draft",
        availability_status="available" if verified else "unavailable",
    )
    a.service_areas.add(area)
    AssistantSkill.objects.create(assistant=a, category=cat, proficiency_level=3)
    if rate:
        AssistantRate.objects.create(
            assistant=a,
            hourly_rate=Decimal(rate),
            effective_from=timezone.now() - timedelta(days=30),
        )
    return a


def request_payload(parent, service, **kw):
    d = {
        "parent": parent.pk,
        "service": service.pk,
        "description": "Take mother to hospital",
        "preferred_date": (timezone.localdate() + timedelta(days=1)).isoformat(),
        "preferred_time": "10:00:00",
        "expected_duration_minutes": 120,
        "location_address": "Bir Hospital",
    }
    d.update(kw)
    return d


def drive_to_task(client_owner, client_admin, parent, service, hours="2.00", expenses="0"):
    """request → submit → quote → approve → convert; returns the task id."""
    r = client_owner.post(reverse("requests"), request_payload(parent, service), format="json")
    assert r.status_code == 201, r.data
    rid = r.data["id"]
    assert client_owner.post(reverse("request-submit", kwargs={"pk": rid})).status_code == 200
    q = client_admin.post(
        reverse("admin-request-quote", kwargs={"pk": rid}),
        {"estimated_hours": hours, "estimated_expenses": expenses},
        format="json",
    )
    assert q.status_code == 201, q.data
    a = client_owner.post(
        reverse("request-approve-quotation", kwargs={"pk": rid}), {"comments": "ok"}, format="json"
    )
    assert a.status_code == 200, a.data
    c = client_admin.post(reverse("admin-request-convert", kwargs={"pk": rid}), {}, format="json")
    assert c.status_code == 201, c.data
    return rid, c.data["id"]
