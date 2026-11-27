"""
The organization/project hierarchy: ordinary models now, with one duty that
isn't obvious from the schema — deleting an Organization or Project must also
clear any UserRole pointing at it, because scope_id is a bare int with no
database FK to enforce that (see user/services/scope_access.py).

The load-bearing claims under test:
  - Organization/Project are ordinary AutoField-keyed rows
  - deleting an organization removes its projects (DB CASCADE) and any
    UserRole scoped to the organization or one of those projects
  - deleting a project clears any UserRole scoped to it
  - an organization-scoped role reaches a project created after the assignment
  - the per-organization role filter
"""

import pytest
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType

from tenancy.db.repository.tenancy_repo import (
    OrganizationRepository,
    OrganizationRoleRepository,
    ProjectRepository,
)
from tenancy.domain.usecase.tenancy_usecase import (
    OrganizationRoleUseCase,
    OrganizationUseCase,
    ProjectUseCase,
)
from tenancy.models import Organization, OrganizationRole, Project
from user.db.repository.permission_repo import PermissionRepository
from user.models import UserProfile, UserRole


@pytest.fixture
def organizations():
    return OrganizationUseCase(OrganizationRepository())


@pytest.fixture
def projects():
    return ProjectUseCase(ProjectRepository())


@pytest.fixture
def org_roles():
    return OrganizationRoleUseCase(OrganizationRoleRepository())


@pytest.mark.django_db
class TestOrdinaryModels:
    def test_organization_and_project_use_plain_autofield_ids(self, organizations, projects):
        org = organizations.create("Acme")
        project = projects.create("Website", org.id)

        assert Organization.objects.get(pk=org.id).name == "Acme"
        assert Project.objects.get(pk=project.id).organization_id == org.id

    def test_creating_a_project_under_a_missing_organization_fails(self, projects):
        from common.exceptions import ObjectNotFoundException

        with pytest.raises(ObjectNotFoundException):
            projects.create("Orphan", 999_999)

        assert not Project.objects.filter(name="Orphan").exists()


@pytest.mark.django_db
class TestDeletionClearsRoles:
    def test_deleting_an_organization_removes_its_projects(self, organizations, projects):
        org = organizations.create("Acme")
        projects.create("Website", org.id)
        projects.create("Mobile", org.id)

        assert organizations.delete(org.id) is True

        assert not Organization.objects.filter(pk=org.id).exists()
        assert Project.objects.count() == 0

    def test_deleting_a_project_leaves_its_organization_intact(self, organizations, projects):
        org = organizations.create("Acme")
        project = projects.create("Website", org.id)

        assert projects.delete(project.id) is True

        assert not Project.objects.filter(pk=project.id).exists()
        assert Organization.objects.filter(pk=org.id).exists()

    def test_deleting_an_organization_clears_a_role_scoped_to_it_directly(
        self, organizations, make_user
    ):
        org = organizations.create("Acme")
        user = make_user(username="d1", email="d1@example.com")
        role = Group.objects.create(name="acme_admin")
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=org.id
        )

        organizations.delete(org.id)

        assert not UserRole.objects.filter(user=user).exists()

    def test_deleting_an_organization_also_clears_roles_scoped_to_its_projects(
        self, organizations, projects, make_user
    ):
        """The case a database FK could not have caught: scope_id has none."""
        org = organizations.create("Acme")
        project = projects.create("Website", org.id)
        user = make_user(username="d2", email="d2@example.com")
        role = Group.objects.create(name="acme_lead")
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="project", scope_id=project.id
        )

        organizations.delete(org.id)

        assert not UserRole.objects.filter(user=user).exists()

    def test_deleting_a_project_clears_a_role_scoped_to_it(
        self, organizations, projects, make_user
    ):
        org = organizations.create("Acme")
        project = projects.create("Website", org.id)
        user = make_user(username="d3", email="d3@example.com")
        role = Group.objects.create(name="acme_lead")
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="project", scope_id=project.id
        )

        projects.delete(project.id)

        assert not UserRole.objects.filter(user=user).exists()

    def test_deleting_an_unrelated_organization_leaves_other_roles_alone(
        self, organizations, make_user
    ):
        acme = organizations.create("Acme")
        globex = organizations.create("Globex")
        user = make_user(username="d4", email="d4@example.com")
        role = Group.objects.create(name="globex_admin")
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=globex.id
        )

        organizations.delete(acme.id)

        assert UserRole.objects.filter(user=user, scope_id=globex.id).exists()


@pytest.mark.django_db
class TestOrganizationRoleFilter:
    def test_lists_only_this_organizations_roles(self, organizations, org_roles):
        acme = organizations.create("Acme")
        globex = organizations.create("Globex")
        acme_admin = Group.objects.create(name="acme_admin")
        globex_admin = Group.objects.create(name="globex_admin")
        org_roles.add(acme.id, acme_admin.id)
        org_roles.add(globex.id, globex_admin.id)

        listed = org_roles.list_for_organization(acme.id)

        assert [entity.role_id for entity in listed] == [acme_admin.id]

    def test_belongs_to_organization_is_the_cross_tenant_guard(self, organizations, org_roles):
        acme = organizations.create("Acme")
        globex = organizations.create("Globex")
        acme_admin = Group.objects.create(name="acme_admin")
        org_roles.add(acme.id, acme_admin.id)

        assert org_roles.belongs_to_organization(acme.id, acme_admin.id) is True
        assert org_roles.belongs_to_organization(globex.id, acme_admin.id) is False

    def test_adding_the_same_role_twice_is_rejected(self, organizations, org_roles):
        from common.exceptions import AlreadyExistsException

        acme = organizations.create("Acme")
        role = Group.objects.create(name="acme_admin")
        org_roles.add(acme.id, role.id)

        with pytest.raises(AlreadyExistsException):
            org_roles.add(acme.id, role.id)

    def test_removing_the_link_leaves_the_role_itself_alone(self, organizations, org_roles):
        acme = organizations.create("Acme")
        role = Group.objects.create(name="acme_admin")
        org_roles.add(acme.id, role.id)

        assert org_roles.remove(acme.id, role.id) is True

        assert not OrganizationRole.objects.filter(organization_id=acme.id).exists()
        assert Group.objects.filter(id=role.id).exists()


@pytest.mark.django_db
class TestScopeGateReachesTenancyModels:
    def test_org_role_covers_a_project_created_after_the_assignment(
        self, organizations, projects, make_user
    ):
        """
        The payoff of resolving scope through RBAC_SCOPE_MODELS at check time
        rather than baking a reachable set at assignment time: a project
        created tomorrow is already covered by an organization role assigned
        today, with no new UserRole row.
        """
        from user.services.scope_access import can_access

        repo = PermissionRepository()
        org = organizations.create("Acme")
        user = make_user(username="h1", email="h1@example.com")
        role = Group.objects.create(name="acme_admin")
        permission, _ = Permission.objects.get_or_create(
            codename="project_can_view",
            content_type=ContentType.objects.get_for_model(UserProfile),
            defaults={"name": "Can view projects"},
        )
        role.permissions.add(permission)
        repo.assign_role_to_user(user.id, role.id, scope_type="organization", scope_id=org.id)

        later_project = projects.create("Built Later", org.id)

        assert repo.user_has_permission(user.id, "project_can_view") is True
        user_role = UserRole.objects.get(user=user)
        assert can_access(user_role, Project, later_project.id) is True

    def test_org_role_does_not_reach_a_sibling_organizations_project(
        self, organizations, projects, make_user
    ):
        from user.services.scope_access import can_access

        acme = organizations.create("Acme")
        globex = organizations.create("Globex")
        globex_project = projects.create("Globex Site", globex.id)
        user = make_user(username="h2", email="h2@example.com")
        role = Group.objects.create(name="acme_admin")
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=acme.id
        )

        user_role = UserRole.objects.get(user=user)
        assert can_access(user_role, Project, globex_project.id) is False
