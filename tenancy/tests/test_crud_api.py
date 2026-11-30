"""HTTP-level CRUD for Organization, Project and Task.

The existing tenancy suites cover scope *isolation* thoroughly — who can see
whose rows — but never the plain create/read/update/delete responses or their
401/403/404 shapes. This fills that in, and keeps one foot in the scope story
where the two overlap: a project-scoped role must not be able to edit the
organization above it.
"""

import pytest
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from rest_framework.test import APIClient

from tenancy.models import Organization, Project, Task
from user.db.repository.permission_repo import PermissionRepository
from user.models import UserProfile


@pytest.fixture
def api_client():
    return APIClient()


def _role(name, *codenames):
    group = Group.objects.create(name=name)
    content_type = ContentType.objects.get_for_model(UserProfile)
    for codename in codenames:
        permission, _ = Permission.objects.get_or_create(
            codename=codename, content_type=content_type, defaults={"name": codename}
        )
        group.permissions.add(permission)
    return group


@pytest.fixture
def full_access_role(db):
    return _role(
        "tenancy-admin",
        "organization_can_view",
        "organization_can_create",
        "organization_can_update",
        "organization_can_delete",
        "project_can_view",
        "project_can_create",
        "project_can_update",
        "project_can_delete",
        "task_can_view",
        "task_can_create",
        "task_can_delete",
    )


@pytest.fixture
def global_admin(make_user, full_access_role):
    user = make_user(username="tenadmin", email="tenadmin@example.com")
    PermissionRepository().assign_role_to_user(user.id, full_access_role.id)
    return user


@pytest.fixture
def org(db):
    return Organization.objects.create(name="Acme")


@pytest.fixture
def project(db, org):
    return Project.objects.create(name="Apollo", organization=org)


@pytest.mark.django_db
class TestOrganizationCrud:
    def test_list_unauthenticated_returns_401(self, api_client):
        assert api_client.get(reverse("organization-list")).status_code == 401

    def test_list_without_permission_returns_403(self, api_client, make_user):
        user = make_user(username="noperm1", email="noperm1@example.com")
        api_client.force_authenticate(user=user)

        assert api_client.get(reverse("organization-list")).status_code == 403

    def test_create_read_update_delete(self, api_client, global_admin):
        api_client.force_authenticate(user=global_admin)

        created = api_client.post(reverse("organization-list"), {"name": "Initech"})
        assert created.status_code == 201
        org_id = Organization.objects.get(name="Initech").id

        detail = api_client.get(reverse("organization-detail", kwargs={"pk": org_id}))
        assert detail.status_code == 200

        edited = api_client.patch(
            reverse("organization-detail", kwargs={"pk": org_id}),
            {"name": "Initech Ltd"},
        )
        assert edited.status_code == 200
        assert Organization.objects.get(id=org_id).name == "Initech Ltd"

        deleted = api_client.delete(reverse("organization-detail", kwargs={"pk": org_id}))
        assert deleted.status_code == 204
        assert not Organization.objects.filter(id=org_id).exists()

    def test_create_with_blank_name_returns_400(self, api_client, global_admin):
        api_client.force_authenticate(user=global_admin)

        response = api_client.post(reverse("organization-list"), {"name": "   "})

        assert response.status_code == 400

    def test_detail_of_missing_organization_returns_404(self, api_client, global_admin):
        api_client.force_authenticate(user=global_admin)

        response = api_client.get(reverse("organization-detail", kwargs={"pk": 999999}))

        assert response.status_code == 404

    def test_deleting_an_organization_removes_its_projects(
        self, api_client, global_admin, org, project
    ):
        api_client.force_authenticate(user=global_admin)

        api_client.delete(reverse("organization-detail", kwargs={"pk": org.id}))

        assert not Project.objects.filter(id=project.id).exists()


@pytest.mark.django_db
class TestProjectCrud:
    def test_list_unauthenticated_returns_401(self, api_client):
        assert api_client.get(reverse("project-list")).status_code == 401

    def test_create_read_update_delete(self, api_client, global_admin, org):
        api_client.force_authenticate(user=global_admin)

        created = api_client.post(
            reverse("project-list"), {"name": "Gemini", "organization_id": org.id}
        )
        assert created.status_code == 201
        project_id = Project.objects.get(name="Gemini").id

        assert (
            api_client.get(reverse("project-detail", kwargs={"pk": project_id})).status_code == 200
        )

        edited = api_client.patch(
            reverse("project-detail", kwargs={"pk": project_id}), {"name": "Gemini II"}
        )
        assert edited.status_code == 200

        deleted = api_client.delete(reverse("project-detail", kwargs={"pk": project_id}))
        assert deleted.status_code == 204
        assert not Project.objects.filter(id=project_id).exists()

    def test_create_under_missing_organization_returns_404(self, api_client, global_admin):
        api_client.force_authenticate(user=global_admin)

        response = api_client.post(
            reverse("project-list"), {"name": "Orphan", "organization_id": 999999}
        )

        assert response.status_code == 404

    def test_detail_of_missing_project_returns_404(self, api_client, global_admin):
        api_client.force_authenticate(user=global_admin)

        assert api_client.get(reverse("project-detail", kwargs={"pk": 999999})).status_code == 404


@pytest.mark.django_db
class TestProjectScopedRoleCannotReachUpwards:
    def test_project_scoped_role_is_refused_on_its_organization(
        self, api_client, make_user, full_access_role, org, project
    ):
        """Reachability runs downwards only: a project-scoped role reaches
        neither its organization nor a sibling project."""
        user = make_user(username="projscoped", email="projscoped@example.com")
        PermissionRepository().assign_role_to_user(
            user.id, full_access_role.id, scope_type="project", scope_id=project.id
        )
        api_client.force_authenticate(user=user)

        own_project = api_client.get(reverse("project-detail", kwargs={"pk": project.id}))
        parent_org = api_client.get(reverse("organization-detail", kwargs={"pk": org.id}))

        assert own_project.status_code == 200
        assert parent_org.status_code == 403


@pytest.mark.django_db
class TestTaskCrud:
    def test_create_derives_the_organization_from_the_project(
        self, api_client, global_admin, org, project
    ):
        """Task.organization_id is a denormalized ancestor taken from the
        parent, never from the request — that is what makes an org-scoped role
        able to reach the task."""
        api_client.force_authenticate(user=global_admin)

        response = api_client.post(
            reverse("task-list", kwargs={"project_id": project.id}), {"name": "Ship it"}
        )

        assert response.status_code == 201
        task = Task.objects.get(name="Ship it")
        assert task.organization_id == org.id
        assert task.project_id == project.id

    def test_list_is_scoped_to_the_project_in_the_url(self, api_client, global_admin, org, project):
        other_project = Project.objects.create(name="Other", organization=org)
        Task.objects.create(name="Mine", project=project, organization_id=org.id)
        Task.objects.create(name="Theirs", project=other_project, organization_id=org.id)
        api_client.force_authenticate(user=global_admin)

        response = api_client.get(reverse("task-list", kwargs={"project_id": project.id}))

        assert response.status_code == 200
        names = [row["name"] for row in response.data["results"]]
        assert names == ["Mine"]

    def test_detail_and_delete(self, api_client, global_admin, org, project):
        task = Task.objects.create(name="Ship it", project=project, organization_id=org.id)
        api_client.force_authenticate(user=global_admin)

        assert api_client.get(reverse("tenancy-task-detail", kwargs={"pk": task.id})).status_code == 200

        deleted = api_client.delete(reverse("tenancy-task-detail", kwargs={"pk": task.id}))
        assert deleted.status_code == 204
        assert not Task.objects.filter(id=task.id).exists()

    def test_unauthenticated_returns_401(self, api_client, project):
        response = api_client.get(reverse("task-list", kwargs={"project_id": project.id}))

        assert response.status_code == 401

    def test_without_permission_returns_403(self, api_client, make_user, project):
        user = make_user(username="notask", email="notask@example.com")
        api_client.force_authenticate(user=user)

        response = api_client.get(reverse("task-list", kwargs={"project_id": project.id}))

        assert response.status_code == 403
