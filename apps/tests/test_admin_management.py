import pytest
from django.core.management import call_command
from django.urls import reverse

from apps.expenses.models import ExpenseCategory
from apps.services.models import Service, ServiceArea, ServiceCategory

pytestmark = pytest.mark.django_db


def test_seed_catalog_is_idempotent_and_sets_no_prices():
    call_command("seed_catalog")
    call_command("seed_catalog")
    assert ServiceCategory.objects.count() == 4
    assert Service.objects.count() == 19
    assert set(ServiceArea.objects.values_list("name", flat=True)) == {
        "Kathmandu",
        "Lalitpur",
        "Bhaktapur",
    }
    assert ExpenseCategory.objects.count() == 5
    assert not Service.objects.first().rates.exists()  # pricing is a business decision


def test_default_staff_roles_are_seeded_and_configurable():
    from django.contrib.auth.models import Group

    names = set(Group.objects.values_list("name", flat=True))
    assert {
        "Super Administrator",
        "Operations Manager",
        "Assistant Verification Officer",
        "Service Manager",
        "Finance Officer",
        "Customer Support Agent",
    } <= names
    finance = Group.objects.get(name="Finance Officer")
    assert finance.permissions.filter(codename="manage_payouts").exists()
    assert not finance.permissions.filter(codename="manage_assistants").exists()


def test_create_staff_command_and_staff_login(anon):
    call_command(
        "create_staff",
        "--email",
        "ops@example.com",
        "--name",
        "Ops Lead",
        "--role",
        "Operations Manager",
        "--password",
        "Sup3r-Secret-pw",
    )
    r = anon.post(
        reverse("auth-login"),
        {"identifier": "ops@example.com", "password": "Sup3r-Secret-pw"},
        format="json",
    )
    assert r.status_code == 200 and r.data["user"]["user_type"] == "admin"
    assert (
        "manage_tasks" in r.data["user"]["permissions"]
        and "manage_payouts" not in r.data["user"]["permissions"]
    )


def test_staff_management_and_account_suspension(world, make_user, client_for, anon):
    w = world
    r = w.c_admin.post(
        reverse("admin-staff"),
        {
            "full_name": "Fin One",
            "email": "fin@example.com",
            "password": "Sup3r-Secret-pw",
            "roles": ["Finance Officer"],
        },
        format="json",
    )
    assert r.status_code == 201, r.data
    assert (
        w.c_admin.post(
            reverse("admin-staff"),
            {
                "full_name": "x",
                "email": "y@example.com",
                "password": "Sup3r-Secret-pw",
                "roles": ["Nope"],
            },
            format="json",
        ).status_code
        == 400
    )
    # a customer can never use staff endpoints, even when granted nothing
    assert client_for(w.owner).get(reverse("admin-staff")).status_code == 403
    # suspend the family owner: reason required, sessions end, login refused
    login = anon.post(
        reverse("auth-login"),
        {"identifier": w.owner.email, "password": "Passw0rd!x"},
        format="json",
    ).data
    url = reverse("admin-account-status", kwargs={"pk": w.owner.pk})
    assert w.c_admin.post(url, {"is_active": False}, format="json").status_code == 400
    assert (
        w.c_admin.post(
            url, {"is_active": False, "reason": "fraud review"}, format="json"
        ).status_code
        == 200
    )
    assert (
        anon.post(
            reverse("auth-login"),
            {"identifier": w.owner.email, "password": "Passw0rd!x"},
            format="json",
        ).status_code
        == 403
    )
    assert anon.post(
        "/api/v1/auth/token/refresh/", {"refresh": login["refresh"]}, format="json"
    ).status_code in (400, 401)
    assert w.c_admin.post(url, {"is_active": True}, format="json").status_code == 200


def test_admin_family_and_parent_views(world):
    w = world
    fam = w.c_admin.get(reverse("admin-family-item", kwargs={"pk": w.family.pk})).data
    assert len(fam["members"]) == 1 and fam["parents"][0]["id"] == w.parent.pk
    par = w.c_admin.get(reverse("admin-parent-item", kwargs={"pk": w.parent.pk})).data
    assert par["full_name"] == "Mother Sharma" and par["families"]
    assert w.c_admin.get(reverse("admin-accounts"), {"user_type": "assistant"}).data["count"] == 1
