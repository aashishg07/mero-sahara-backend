"""One contract, eight resources.

The point of the lookup endpoints is that a client writes one <Select> adapter,
not one per resource. That only holds if every row is exactly {id, label} and
every response carries the same pagination envelope — so it is asserted once,
parametrized, rather than trusted per module.
"""

import pytest
from django.contrib.auth.models import Group, Permission, User
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from rest_framework.test import APIClient

from geodata.models import District, Municipality, Province, Ward
from tenancy.models import Organization, Project
from user.db.repository.permission_repo import PermissionRepository
from user.models import UserProfile

ENVELOPE_KEYS = {"links", "total_pages", "count", "current_page", "page_size", "results"}

# resource name -> (url name, permission codename or None for public)
LOOKUPS = {
    "users": ("user-lookup", "user_can_view"),
    "roles": ("role-lookup", "role_can_view"),
    "organizations": ("organization-lookup", "organization_can_view"),
    "projects": ("project-lookup", "project_can_view"),
    "provinces": ("province-lookup", None),
    "districts": ("district-lookup", None),
    "municipalities": ("municipality-lookup", None),
    "wards": ("ward-lookup", None),
}

GATED = {name: spec for name, spec in LOOKUPS.items() if spec[1]}


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def seeded(db):
    """One row per resource, so every lookup returns something."""
    province = Province.objects.create(name="Bagmati", cbs_code=3)
    district = District.objects.create(name="Kathmandu", province=province, cbs_code=27)
    municipality = Municipality.objects.create(
        name="Budhanilkantha", province=province, district=district, cbs_code=2701
    )
    Ward.objects.create(ward_number=12, municipality=municipality)
    org = Organization.objects.create(name="Acme")
    Project.objects.create(name="Apollo", organization=org)
    Group.objects.create(name="Editor")
    user = User.objects.create_user(username="lookupee", email="l@example.com", password="x")
    UserProfile.objects.create(
        user=user, username="lookupee", email="l@example.com", first_name="Look", last_name="Ee"
    )
    return {"province": province, "district": district, "municipality": municipality}


@pytest.fixture
def all_perms_user(db):
    user = User.objects.create_user(username="lookadmin", email="la@example.com", password="x")
    UserProfile.objects.create(user=user, username="lookadmin", email="la@example.com")
    group = Group.objects.create(name="lookup-everything")
    content_type = ContentType.objects.get_for_model(UserProfile)
    for _, codename in LOOKUPS.values():
        if codename:
            permission, _ = Permission.objects.get_or_create(
                codename=codename, content_type=content_type, defaults={"name": codename}
            )
            group.permissions.add(permission)
    PermissionRepository().assign_role_to_user(user.id, group.id)
    return user


@pytest.mark.django_db
@pytest.mark.parametrize("resource", list(LOOKUPS), ids=list(LOOKUPS))
class TestLookupShape:
    def test_rows_are_exactly_id_and_label(self, resource, api_client, all_perms_user, seeded):
        api_client.force_authenticate(user=all_perms_user)

        response = api_client.get(reverse(LOOKUPS[resource][0]))

        assert response.status_code == 200
        assert response.data["results"], f"{resource} lookup returned no rows to check"
        for row in response.data["results"]:
            assert set(row) == {"id", "label"}, f"{resource} row is {sorted(row)}"
            assert isinstance(row["id"], int)
            assert isinstance(row["label"], str) and row["label"].strip()

    def test_carries_the_standard_pagination_envelope(
        self, resource, api_client, all_perms_user, seeded
    ):
        api_client.force_authenticate(user=all_perms_user)

        response = api_client.get(reverse(LOOKUPS[resource][0]))

        assert ENVELOPE_KEYS <= set(response.data), (
            f"{resource} envelope is {sorted(response.data)}"
        )

    def test_page_size_is_honoured(self, resource, api_client, all_perms_user, seeded):
        api_client.force_authenticate(user=all_perms_user)

        response = api_client.get(reverse(LOOKUPS[resource][0]), {"page_size": 1})

        assert response.data["page_size"] == 1
        assert len(response.data["results"]) <= 1


@pytest.mark.django_db
@pytest.mark.parametrize("resource", list(GATED), ids=list(GATED))
class TestLookupIsGated:
    """A lookup is not public just because it is small — a name list is still
    information. Each gated lookup requires the same permission as its list."""

    def test_unauthenticated_returns_401(self, resource, api_client, seeded):
        assert api_client.get(reverse(GATED[resource][0])).status_code == 401

    def test_without_the_permission_returns_403(self, resource, api_client, db, seeded):
        user = User.objects.create_user(username=f"np-{resource}", password="x")
        UserProfile.objects.create(user=user, username=user.username)
        api_client.force_authenticate(user=user)

        assert api_client.get(reverse(GATED[resource][0])).status_code == 403


@pytest.mark.django_db
class TestLookupSearch:
    def test_search_narrows_users(self, api_client, all_perms_user, seeded):
        api_client.force_authenticate(user=all_perms_user)

        hit = api_client.get(reverse("user-lookup"), {"search": "lookupee"})
        miss = api_client.get(reverse("user-lookup"), {"search": "zzzznomatch"})

        assert any(row["label"] == "Look Ee" for row in hit.data["results"])
        assert miss.data["results"] == []

    def test_search_narrows_organizations(self, api_client, all_perms_user, seeded):
        Organization.objects.create(name="Other Co")
        api_client.force_authenticate(user=all_perms_user)

        response = api_client.get(reverse("organization-lookup"), {"search": "acm"})

        assert [row["label"] for row in response.data["results"]] == ["Acme"]

    def test_user_label_falls_back_to_username(self, api_client, all_perms_user, db, seeded):
        """UserProfile keeps username/first/last denormalised; a profile with no
        name must still produce a usable label rather than a blank one."""
        nameless = User.objects.create_user(username="nonamer", password="x")
        UserProfile.objects.create(user=nameless, username="nonamer")
        api_client.force_authenticate(user=all_perms_user)

        response = api_client.get(reverse("user-lookup"), {"search": "nonamer"})

        assert [row["label"] for row in response.data["results"]] == ["nonamer"]

    def test_ward_label_is_derived_from_its_number(self, api_client, all_perms_user, seeded):
        """Ward is the one resource with no name column at all."""
        api_client.force_authenticate(user=all_perms_user)

        response = api_client.get(reverse("ward-lookup"))

        assert response.data["results"][0]["label"] == "Ward 12"

    def test_districts_cascade_by_province(self, api_client, all_perms_user, seeded):
        other = Province.objects.create(name="Gandaki", cbs_code=4)
        District.objects.create(name="Kaski", province=other, cbs_code=40)
        api_client.force_authenticate(user=all_perms_user)

        response = api_client.get(
            reverse("district-lookup"), {"province": seeded["province"].cbs_code}
        )

        assert [row["label"] for row in response.data["results"]] == ["Kathmandu"]


@pytest.mark.django_db
class TestLookupOrdering:
    def test_pages_do_not_repeat_or_drop_rows(self, api_client, all_perms_user, db):
        """lookup_page orders by (label, id). Without an ORDER BY, LIMIT/OFFSET
        can return the same row on two pages or skip one entirely."""
        for name in ["Delta", "Alpha", "Charlie", "Bravo"]:
            Organization.objects.create(name=name)
        api_client.force_authenticate(user=all_perms_user)

        first = api_client.get(reverse("organization-lookup"), {"page": 1, "page_size": 2})
        second = api_client.get(reverse("organization-lookup"), {"page": 2, "page_size": 2})

        labels = [r["label"] for r in first.data["results"]] + [
            r["label"] for r in second.data["results"]
        ]
        assert labels == ["Alpha", "Bravo", "Charlie", "Delta"]
        assert len(set(labels)) == 4
