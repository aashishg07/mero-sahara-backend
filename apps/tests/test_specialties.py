import pytest
from django.urls import reverse

from apps.assistants.models import Assistant
from apps.assistants.tags import keywords_for_service, normalize_tags

from .factories import make_assistant, request_payload

pytestmark = pytest.mark.django_db

SIGNUP = {
    "user_type": "assistant",
    "full_name": "Sita Helper",
    "phone_number": "9811122233",
    "password": "Str0ngPass!9",
}


def test_tag_normalization():
    assert (
        normalize_tags("Hospital Visits, hospital visits ,Elderly   Care;;  ")
        == "hospital visits, elderly care"
    )
    assert normalize_tags(["  Pharmacy ", "pharmacy", "Paperwork"]) == "pharmacy, paperwork"
    assert normalize_tags(None) == ""


def test_assistant_signup_requires_qualifications_and_specialties(anon):
    r = anon.post(reverse("auth-signup"), SIGNUP, format="json")
    assert r.status_code == 400
    assert set(r.data["errors"]) == {"qualifications", "specialties"}
    r = anon.post(
        reverse("auth-signup"),
        {**SIGNUP, "qualifications": "x", "specialties": " , "},
        format="json",
    )
    assert r.status_code == 400 and "specialties" in r.data["errors"]


def test_assistant_signup_stores_profile_and_tags_as_text(anon):
    body = {
        **SIGNUP,
        "qualifications": "SLC, first-aid certificate",
        "years_of_experience": 4,
        "specialties": ["Hospital Visits", "hospital visits", "Elderly Care"],
    }
    r = anon.post(reverse("auth-signup"), body, format="json")
    assert r.status_code == 201, r.data
    assert r.data["assistant"]["specialties"] == "hospital visits, elderly care"
    assert r.data["assistant"]["specialty_tags"] == ["hospital visits", "elderly care"]
    a = Assistant.objects.get()
    assert a.specialties == "hospital visits, elderly care"  # a plain text column
    assert a.qualifications == "SLC, first-aid certificate" and a.years_of_experience == 4
    assert a.verification_status == "draft"


def test_customer_signup_ignores_assistant_fields(anon):
    r = anon.post(
        reverse("auth-signup"),
        {
            "user_type": "customer",
            "full_name": "C",
            "email": "c@x.com",
            "password": "Str0ngPass!9",
            "qualifications": "x",
            "specialties": "y",
        },
        format="json",
    )
    assert r.status_code == 201 and "assistant" not in r.data
    assert not Assistant.objects.exists()


def test_profile_update_accepts_string_or_list_and_submission_needs_them(
    world, make_user, client_for
):
    user = make_user("assistant", name="Fresh")
    c = client_for(user)
    c.post(reverse("assistant-register"))
    missing = c.get(reverse("assistant-profile")).data["missing_for_submission"]
    assert "qualifications" in missing and "at least one specialty tag" in missing
    r = c.patch(
        reverse("assistant-profile"),
        {
            "qualifications": "BSc Nursing",
            "years_of_experience": 2,
            "specialties": "Pharmacy, Paperwork",
        },
        format="json",
    )
    assert r.status_code == 200 and r.data["specialty_tags"] == ["pharmacy", "paperwork"]
    r = c.patch(
        reverse("assistant-profile"),
        {"specialties": ["Government Offices", "pharmacy"]},
        format="json",
    )
    assert r.data["specialties"] == "government offices, pharmacy"
    assert (
        c.patch(reverse("assistant-profile"), {"specialties": 5}, format="json").status_code == 400
    )
    assert (
        c.patch(reverse("assistant-profile"), {"specialties": "x" * 41}, format="json").status_code
        == 400
    )
    assert (
        c.patch(
            reverse("assistant-profile"), {"years_of_experience": 99}, format="json"
        ).status_code
        == 400
    )


def test_service_tags_are_admin_managed(world):
    w = world
    r = w.c_admin.patch(
        reverse("admin-service-item", kwargs={"pk": w.svc.pk}),
        {"specialty_tags": "Hospital, Doctor Appointments"},
        format="json",
    )
    assert r.status_code == 200 and r.data["specialty_tags"] == "hospital, doctor appointments"
    w.svc.refresh_from_db()
    assert {"hospital", "doctor appointments"} <= keywords_for_service(w.svc)


def _set(a, **kw):
    for k, v in kw.items():
        setattr(a, k, v)
    a.save()


def test_requests_route_to_specialists_first(world, make_user):
    w = world
    pharmacy = make_assistant(make_user, w.cat, w.area, name="Pharmacy Person")
    hospital = make_assistant(make_user, w.cat, w.area, name="Hospital Specialist")
    make_assistant(make_user, w.cat, w.area, name="Generalist")
    _set(w.assistant, specialties="")  # world's assistant: no tags
    _set(pharmacy, specialties="pharmacy, shopping", qualifications="Pharmacy assistant")
    _set(
        hospital,
        specialties="hospital accompaniment, elderly care",
        qualifications="Nursing aide",
        years_of_experience=6,
    )
    w.c_admin.patch(
        reverse("admin-service-item", kwargs={"pk": w.svc.pk}),
        {"specialty_tags": "hospital, elderly"},
        format="json",
    )

    rid = w.c_owner.post(
        reverse("requests"), {**request_payload(w.parent, w.svc), "submit": True}, format="json"
    ).data["id"]
    sug = w.c_admin.get(reverse("admin-request-suggested", kwargs={"pk": rid})).data
    assert sug[0]["full_name"] == "Hospital Specialist"
    assert sug[0]["specialty_match"] is True and "hospital accompaniment" in sug[0]["matched_tags"]
    assert sug[0]["qualifications"] == "Nursing aide" and sug[0]["years_of_experience"] == 6
    others = {r["full_name"]: r["specialty_match"] for r in sug[1:]}
    assert others["Pharmacy Person"] is False and others["Generalist"] is False
    # the same ranking is used once it is a task
    q = w.c_admin.post(
        reverse("admin-request-quote", kwargs={"pk": rid}), {"estimated_hours": "2"}, format="json"
    )
    w.c_owner.post(reverse("request-approve-quotation", kwargs={"pk": rid}), {}, format="json")
    tid = w.c_admin.post(
        reverse("admin-request-convert", kwargs={"pk": rid}), {}, format="json"
    ).data["id"]
    elig = w.c_admin.get(reverse("admin-task-eligible", kwargs={"pk": tid})).data
    assert elig[0]["full_name"] == "Hospital Specialist" and q.status_code == 201


def test_staff_is_told_who_to_assign_when_a_request_arrives(world, make_user):
    from apps.notifications.models import Notification

    w = world
    h = make_assistant(make_user, w.cat, w.area, name="Hospital Specialist")
    _set(h, specialties="hospital visits")
    w.c_owner.post(
        reverse("requests"), {**request_payload(w.parent, w.svc), "submit": True}, format="json"
    )
    msg = (
        Notification.objects.filter(recipient=w.admin, notification_type="request_submitted")
        .first()
        .message
    )
    assert "Suggested: Hospital Specialist (hospital visits)" in msg


def test_admin_can_search_assistants_by_specialty_and_families_see_qualifications(
    world, make_user, client_for
):
    w = world
    _set(
        w.assistant,
        specialties="hospital visits, elderly care",
        qualifications="Nursing aide",
        years_of_experience=5,
    )
    other = make_assistant(make_user, w.cat, w.area, name="Other")
    _set(other, specialties="shopping")
    found = w.c_admin.get(reverse("admin-assistants"), {"specialty": "Elderly Care"}).data[
        "results"
    ]
    assert [a["id"] for a in found] == [w.assistant.pk]
    assert (
        w.c_admin.get(reverse("admin-assistants"), {"specialty": "hospital, shopping"}).data[
            "count"
        ]
        == 0
    )  # all tags must match

    from .factories import drive_to_task

    _, tid = drive_to_task(w.c_owner, w.c_admin, w.parent, w.svc)
    w.c_admin.post(
        reverse("admin-task-assign", kwargs={"pk": tid}),
        {"assistant": w.assistant.pk},
        format="json",
    )
    info = w.c_owner.get(reverse("task-detail", kwargs={"pk": tid})).data["assistant_info"]
    assert info["qualifications"] == "Nursing aide" and info["years_of_experience"] == 5
    assert info["specialty_tags"] == ["hospital visits", "elderly care"]
