"""
Task: the level below Project, added specifically to prove denormalized
ancestor-column reachability against real code rather than by assertion.

The load-bearing claims under test:
  - Task.organization_id is always derived from its project's organization,
    never accepted from the caller
  - a Task is reachable by BOTH an organization-scoped role (via
    organization_id) and a project-scoped role (via project_id) — same
    resource, two different can_access branches
  - Task's list/create endpoints are genuinely nested
    (/projects/<project_id>/tasks/) and therefore scope-gated by the existing
    decorator, unlike organization-list/project-list's flat + query-param
    shape (see docs/USER_SCOPE.md, "Known limitations")
"""

import pytest
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from rest_framework.test import APIClient

from tenancy.db.repository.tenancy_repo import (
    OrganizationRepository,
    ProjectRepository,
    TaskRepository,
)
from tenancy.domain.usecase.tenancy_usecase import OrganizationUseCase, ProjectUseCase, TaskUseCase
from tenancy.models import Task
from user.db.repository.permission_repo import PermissionRepository
from user.models import UserProfile, UserRole
from user.services.scope_access import can_access


@pytest.fixture
def organizations():
    return OrganizationUseCase(OrganizationRepository())


@pytest.fixture
def projects():
    return ProjectUseCase(ProjectRepository())


@pytest.fixture
def tasks():
    return TaskUseCase(TaskRepository())


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def role_with_perms(db):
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
def hierarchy(organizations, projects, tasks):
    org_a = organizations.create("Acme")
    org_b = organizations.create("Globex")
    project_a1 = projects.create("A1", org_a.id)
    project_a2 = projects.create("A2", org_a.id)
    project_b1 = projects.create("B1", org_b.id)
    task_a1 = tasks.create("Task A1", project_a1.id)
    task_a2 = tasks.create("Task A2", project_a2.id)
    task_b1 = tasks.create("Task B1", project_b1.id)
    return {
        "org_a": org_a,
        "org_b": org_b,
        "project_a1": project_a1,
        "project_a2": project_a2,
        "project_b1": project_b1,
        "task_a1": task_a1,
        "task_a2": task_a2,
        "task_b1": task_b1,
    }


@pytest.mark.django_db
class TestDerivation:
    def test_organization_id_is_derived_from_the_parent_project(self, tasks, hierarchy):
        task = tasks.create("New Task", hierarchy["project_a1"].id)
        assert task.organization_id == hierarchy["org_a"].id

    def test_organization_id_cannot_be_supplied_by_the_caller(self, tasks, hierarchy):
        """TaskEntity/TaskCreateSerializer have no organization_id field at
        all — this pins that create() only ever takes name + project_id."""
        import inspect

        assert "organization_id" not in inspect.signature(tasks.create).parameters

    def test_creating_under_a_missing_project_fails(self, tasks):
        from common.exceptions import ObjectNotFoundException

        with pytest.raises(ObjectNotFoundException):
            tasks.create("Orphan", 999_999)


@pytest.mark.django_db
class TestListForProject:
    def test_lists_only_that_projects_tasks(self, tasks, hierarchy):
        result = tasks.list_for_project(hierarchy["project_a1"].id)
        names = [row["name"] for row in result["results"]]
        assert names == ["Task A1"]
        assert "Task A2" not in names
        assert "Task B1" not in names


@pytest.mark.django_db
class TestAncestorReachability:
    """
    The point of the exercise: can_access(role, Task, task_id) must reach the
    same Task through two different columns depending on the caller's own
    scope_type — this is what makes denormalizing organization_id onto Task
    worth doing at all.
    """

    def test_organization_scoped_role_reaches_a_task_via_organization_id(
        self, make_user, role_with_perms, hierarchy
    ):
        user = make_user(username="t1", email="t1@example.com")
        role = role_with_perms("acme_admin", ["task_can_view"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=hierarchy["org_a"].id
        )
        user_role = UserRole.objects.get(user=user)

        # Reaches BOTH projects' tasks under the same organization — no
        # per-project row, the whole payoff of the hierarchy.
        assert can_access(user_role, Task, hierarchy["task_a1"].id) is True
        assert can_access(user_role, Task, hierarchy["task_a2"].id) is True
        assert can_access(user_role, Task, hierarchy["task_b1"].id) is False

    def test_project_scoped_role_reaches_a_task_via_project_id(
        self, make_user, role_with_perms, hierarchy
    ):
        user = make_user(username="t2", email="t2@example.com")
        role = role_with_perms("a1_lead", ["task_can_view"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="project", scope_id=hierarchy["project_a1"].id
        )
        user_role = UserRole.objects.get(user=user)

        assert can_access(user_role, Task, hierarchy["task_a1"].id) is True
        # Sibling project under the SAME organization is still denied — a
        # project-scoped role does not reach up to its organization's other
        # projects, only an organization-scoped role does.
        assert can_access(user_role, Task, hierarchy["task_a2"].id) is False
        assert can_access(user_role, Task, hierarchy["task_b1"].id) is False

    def test_global_role_reaches_every_task(self, make_user, role_with_perms, hierarchy):
        user = make_user(username="t3", email="t3@example.com")
        role = role_with_perms("sysadmin", ["task_can_view"])
        PermissionRepository().assign_role_to_user(user.id, role.id)
        user_role = UserRole.objects.get(user=user)

        assert can_access(user_role, Task, hierarchy["task_a1"].id) is True
        assert can_access(user_role, Task, hierarchy["task_b1"].id) is True


@pytest.mark.django_db
class TestNestedEndpointsAreScopeGated:
    """
    Unlike project-list/?organization_id=, this list endpoint is a real
    nested path (/projects/<project_id>/tasks/) — scope_from_url only reads
    URL kwargs, so this is what actually lets it be scope-checked at all.
    """

    def test_project_scoped_role_can_list_its_own_projects_tasks(
        self, api_client, make_user, role_with_perms, hierarchy
    ):
        user = make_user(username="t4", email="t4@example.com")
        role = role_with_perms("a1_lead2", ["task_can_view"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="project", scope_id=hierarchy["project_a1"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.get(f"/api/v1/projects/{hierarchy['project_a1'].id}/tasks/")

        assert response.status_code == 200

    def test_project_scoped_role_cannot_list_a_sibling_projects_tasks(
        self, api_client, make_user, role_with_perms, hierarchy
    ):
        user = make_user(username="t5", email="t5@example.com")
        role = role_with_perms("a1_lead3", ["task_can_view"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="project", scope_id=hierarchy["project_a1"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.get(f"/api/v1/projects/{hierarchy['project_a2'].id}/tasks/")

        assert response.status_code == 403

    def test_task_detail_denies_an_unrelated_organizations_role(
        self, api_client, make_user, role_with_perms, hierarchy
    ):
        user = make_user(username="t6", email="t6@example.com")
        role = role_with_perms("globex_admin", ["task_can_view"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=hierarchy["org_b"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.get(f"/api/v1/tenancy-tasks/{hierarchy['task_a1'].id}/")

        assert response.status_code == 403

    def test_task_detail_allows_the_owning_organizations_role(
        self, api_client, make_user, role_with_perms, hierarchy
    ):
        user = make_user(username="t7", email="t7@example.com")
        role = role_with_perms("acme_admin2", ["task_can_view"])
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=hierarchy["org_a"].id
        )
        api_client.force_authenticate(user=user)

        response = api_client.get(f"/api/v1/tenancy-tasks/{hierarchy['task_a1'].id}/")

        assert response.status_code == 200


@pytest.mark.django_db
class TestNoUnscopedTaskCollectionRoute:
    """Task list/create must exist only under /projects/{project_id}/tasks/.

    require_permission's scope_from_url reads URL kwargs, so the project_id path
    segment is what makes those two scope-checkable at all. During the router
    migration the leftover @action decorators on task_list/task_add made the
    router publish /tasks/task_list/ and /tasks/task_add/ as well — collection
    routes with no project_id to check against. This pins that they are gone.
    """

    def test_task_list_is_only_reachable_nested_under_a_project(self):
        from django.urls import get_resolver

        paths = []

        def walk(resolver, prefix=""):
            for pattern in resolver.url_patterns:
                current = prefix + str(pattern.pattern)
                if hasattr(pattern, "url_patterns"):
                    walk(pattern, current)
                else:
                    paths.append(current)

        walk(get_resolver())
        task_collection = [
            p for p in paths if "tasks/" in p and "task_list" in p or "task_add" in p
        ]
        assert task_collection == [], f"unscoped task routes present: {task_collection}"

    def test_the_nested_route_still_resolves(self, hierarchy):
        assert reverse("task-list", kwargs={"project_id": hierarchy["project_a1"].id})
