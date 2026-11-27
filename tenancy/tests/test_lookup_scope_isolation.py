"""The lookup endpoints must not leak across tenants.

This is the failure docs/USER_SCOPE.md warns about: the scope *gate*
(@require_permission's scope=) authorizes acting on one named resource and does
nothing to filter a list. A lookup is a list. So organization-lookup and
project-lookup have to reuse the same resolve_list_scope filtering the full
lists use, or any holder of organization_can_view / project_can_view reads every
tenant's names — which is exactly the kind of endpoint that gets added later
"because it's only id and label".
"""

import pytest
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from rest_framework.test import APIClient

from tenancy.models import Organization, Project
from user.db.repository.permission_repo import PermissionRepository
from user.models import UserProfile


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def role_with_perms(db):
    def _make(name, codenames):
        group = Group.objects.create(name=name)
        content_type = ContentType.objects.get_for_model(UserProfile)
        for codename in codenames:
            permission, _ = Permission.objects.get_or_create(
                codename=codename, content_type=content_type, defaults={"name": codename}
            )
            group.permissions.add(permission)
        return group

    return _make


@pytest.fixture
def two_tenants(db):
    org_a = Organization.objects.create(name="Alpha Org")
    org_b = Organization.objects.create(name="Beta Org")
    return {
        "org_a": org_a,
        "org_b": org_b,
        "project_a": Project.objects.create(name="Alpha Project", organization=org_a),
        "project_b": Project.objects.create(name="Beta Project", organization=org_b),
    }


def _labels(response):
    return [row["label"] for row in response.data["results"]]


@pytest.mark.django_db
class TestOrganizationLookupIsolation:
    def test_org_scoped_role_sees_only_its_own_organization(
        self, api_client, make_user, role_with_perms, two_tenants
    ):
        user = make_user(username="lk1", email="lk1@example.com")
        role = role_with_perms("lk_org_view", ["organization_can_view"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=two_tenants["org_a"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.get(reverse("organization-lookup"))

        assert response.status_code == 200
        assert _labels(response) == ["Alpha Org"]

    def test_global_role_sees_every_organization(
        self, api_client, make_user, role_with_perms, two_tenants
    ):
        user = make_user(username="lk2", email="lk2@example.com")
        role = role_with_perms("lk_org_view_global", ["organization_can_view"])
        PermissionRepository().assign_role_to_user(user.id, role.id)
        api_client.force_authenticate(user=user)

        response = api_client.get(reverse("organization-lookup"))

        assert sorted(_labels(response)) == ["Alpha Org", "Beta Org"]

    def test_roleless_caller_sees_nothing(
        self, api_client, make_user, role_with_perms, two_tenants
    ):
        """A permission granted directly, with no UserRole, must fail closed."""
        user = make_user(username="lk3", email="lk3@example.com")
        content_type = ContentType.objects.get_for_model(UserProfile)
        permission, _ = Permission.objects.get_or_create(
            codename="organization_can_view",
            content_type=content_type,
            defaults={"name": "view org"},
        )
        user.user_permissions.add(permission)
        api_client.force_authenticate(user=user)

        response = api_client.get(reverse("organization-lookup"))

        assert response.status_code == 200
        assert response.data["results"] == []


@pytest.mark.django_db
class TestProjectLookupIsolation:
    def test_org_scoped_role_sees_only_its_own_projects(
        self, api_client, make_user, role_with_perms, two_tenants
    ):
        user = make_user(username="lk4", email="lk4@example.com")
        role = role_with_perms("lk_proj_view", ["project_can_view"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=two_tenants["org_a"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.get(reverse("project-lookup"))

        assert _labels(response) == ["Alpha Project"]

    def test_requesting_another_orgs_id_does_not_widen(
        self, api_client, make_user, role_with_perms, two_tenants
    ):
        """organization_id can only narrow within the caller's own scope."""
        user = make_user(username="lk5", email="lk5@example.com")
        role = role_with_perms("lk_proj_view2", ["project_can_view"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=two_tenants["org_a"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.get(
            reverse("project-lookup"), {"organization_id": two_tenants["org_b"].id}
        )

        assert response.status_code == 200
        assert response.data["results"] == []

    def test_project_scoped_role_sees_only_its_one_project(
        self, api_client, make_user, role_with_perms, two_tenants
    ):
        user = make_user(username="lk6", email="lk6@example.com")
        role = role_with_perms("lk_proj_view3", ["project_can_view"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="project", scope_id=two_tenants["project_a"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.get(reverse("project-lookup"))

        assert _labels(response) == ["Alpha Project"]

    def test_non_integer_organization_id_returns_400(
        self, api_client, make_user, role_with_perms, two_tenants
    ):
        user = make_user(username="lk7", email="lk7@example.com")
        role = role_with_perms("lk_proj_view4", ["project_can_view"])
        PermissionRepository().assign_role_to_user(user.id, role.id)
        api_client.force_authenticate(user=user)

        response = api_client.get(reverse("project-lookup"), {"organization_id": "abc"})

        assert response.status_code == 400
