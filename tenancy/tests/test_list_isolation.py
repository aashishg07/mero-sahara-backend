"""
Regression coverage for the data-filtering gap the RBAC audit found and
closed: organization-list/, project-list/, organization-add/, project-add/
used to return/accept data across tenants because they don't name a single
resource in a URL kwarg for @require_permission's scope= to check. See
tenancy_viewsets.py::_list_restriction and docs/USER_SCOPE.md.
"""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from tenancy.db.repository.tenancy_repo import OrganizationRepository, ProjectRepository
from tenancy.domain.usecase.tenancy_usecase import OrganizationUseCase, ProjectUseCase
from user.db.repository.permission_repo import PermissionRepository


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def organizations():
    return OrganizationUseCase(OrganizationRepository())


@pytest.fixture
def projects():
    return ProjectUseCase(ProjectRepository())


@pytest.fixture
def role_with_perms(db):
    from django.contrib.auth.models import Group, Permission
    from django.contrib.contenttypes.models import ContentType

    from user.models import UserProfile

    def _make(name, codes):
        group = Group.objects.create(name=name)
        content_type = ContentType.objects.get_for_model(UserProfile)
        perms = []
        for code in codes:
            perm, _ = Permission.objects.get_or_create(
                codename=code, content_type=content_type, defaults={"name": code}
            )
            perms.append(perm)
        group.permissions.set(perms)
        return group

    return _make


@pytest.fixture
def hierarchy(organizations, projects):
    org_a = organizations.create("List Isolation Org A")
    org_b = organizations.create("List Isolation Org B")
    project_a1 = projects.create("A1", org_a.id)
    project_b1 = projects.create("B1", org_b.id)
    return {"org_a": org_a, "org_b": org_b, "project_a1": project_a1, "project_b1": project_b1}


@pytest.mark.django_db
class TestOrganizationListIsolation:
    def test_org_scoped_role_sees_only_its_own_organization(
        self, api_client, make_user, role_with_perms, hierarchy
    ):
        user = make_user(username="li1", email="li1@example.com")
        role = role_with_perms("li_org_a_admin", ["organization_can_view"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=hierarchy["org_a"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.get(reverse("organization-list"))

        names = {row["name"] for row in response.data["results"]}
        assert names == {"List Isolation Org A"}

    def test_project_scoped_role_sees_only_its_projects_organization(
        self, api_client, make_user, role_with_perms, hierarchy
    ):
        user = make_user(username="li2", email="li2@example.com")
        role = role_with_perms("li_proj_a1_lead", ["organization_can_view"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="project", scope_id=hierarchy["project_a1"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.get(reverse("organization-list"))

        names = {row["name"] for row in response.data["results"]}
        assert names == {"List Isolation Org A"}

    def test_global_role_still_sees_everything(
        self, api_client, make_user, role_with_perms, hierarchy
    ):
        user = make_user(username="li3", email="li3@example.com")
        role = role_with_perms("li_global", ["organization_can_view"])
        PermissionRepository().assign_role_to_user(user.id, role.id)
        api_client.force_authenticate(user=user)

        response = api_client.get(reverse("organization-list"))

        names = {row["name"] for row in response.data["results"]}
        assert {"List Isolation Org A", "List Isolation Org B"}.issubset(names)


@pytest.mark.django_db
class TestProjectListIsolation:
    def test_org_scoped_role_sees_only_its_organizations_projects(
        self, api_client, make_user, role_with_perms, hierarchy
    ):
        user = make_user(username="li4", email="li4@example.com")
        role = role_with_perms("li_org_a_admin2", ["project_can_view"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=hierarchy["org_a"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.get(reverse("project-list"))

        names = {row["name"] for row in response.data["results"]}
        assert names == {"A1"}

    def test_org_scoped_role_tampering_the_organization_id_param_is_ignored(
        self, api_client, make_user, role_with_perms, hierarchy
    ):
        """Requesting another org's id via the query param must not widen
        (or silently substitute) what the caller can already see."""
        user = make_user(username="li5", email="li5@example.com")
        role = role_with_perms("li_org_a_admin3", ["project_can_view"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=hierarchy["org_a"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.get(
            reverse("project-list"), {"organization_id": hierarchy["org_b"].id}
        )

        assert response.data["results"] == []

    def test_project_scoped_role_sees_only_its_own_project(
        self, api_client, make_user, role_with_perms, hierarchy
    ):
        user = make_user(username="li6", email="li6@example.com")
        role = role_with_perms("li_proj_a1_lead2", ["project_can_view"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="project", scope_id=hierarchy["project_a1"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.get(reverse("project-list"))

        names = {row["name"] for row in response.data["results"]}
        assert names == {"A1"}


@pytest.mark.django_db
class TestCreateOwnershipValidation:
    def test_global_role_can_create_an_organization(self, api_client, make_user, role_with_perms):
        user = make_user(username="li7", email="li7@example.com")
        role = role_with_perms("li_org_creator", ["organization_can_create"])
        PermissionRepository().assign_role_to_user(user.id, role.id)  # scope_type="global"
        api_client.force_authenticate(user=user)

        response = api_client.post(reverse("organization-list"), {"name": "Allowed"}, format="json")
        assert response.status_code == 201

    def test_organization_scoped_role_cannot_create_a_new_organization(
        self, api_client, make_user, role_with_perms, hierarchy
    ):
        """A root entity has no existing parent to authorize a scoped role
        against, so only a global role may mint one."""
        user = make_user(username="li7b", email="li7b@example.com")
        role = role_with_perms("li_org_a_creator", ["organization_can_create"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=hierarchy["org_a"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.post(reverse("organization-list"), {"name": "Denied"}, format="json")
        assert response.status_code == 403

    def test_organization_scoped_role_cannot_create_a_project_under_another_org(
        self, api_client, make_user, role_with_perms, hierarchy
    ):
        user = make_user(username="li8", email="li8@example.com")
        role = role_with_perms("li_org_a_pm", ["project_can_create"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=hierarchy["org_a"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.post(
            reverse("project-list"),
            {"name": "Injected", "organization_id": hierarchy["org_b"].id},
            format="json",
        )

        assert response.status_code == 403

    def test_organization_scoped_role_can_create_a_project_under_its_own_org(
        self, api_client, make_user, role_with_perms, hierarchy
    ):
        user = make_user(username="li9", email="li9@example.com")
        role = role_with_perms("li_org_a_pm2", ["project_can_create"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=hierarchy["org_a"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.post(
            reverse("project-list"),
            {"name": "Legit", "organization_id": hierarchy["org_a"].id},
            format="json",
        )

        assert response.status_code == 201

    def test_project_scoped_role_cannot_create_any_project(
        self, api_client, make_user, role_with_perms, hierarchy
    ):
        user = make_user(username="li10", email="li10@example.com")
        role = role_with_perms("li_proj_a1_pm", ["project_can_create"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="project", scope_id=hierarchy["project_a1"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.post(
            reverse("project-list"),
            {"name": "Nope", "organization_id": hierarchy["org_a"].id},
            format="json",
        )

        assert response.status_code == 403
