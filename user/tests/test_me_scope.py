"""
What GET /user/me/ tells a client about scope.

This response is the entire discovery mechanism: a client learns where its
own role sits, with no second request. The assertions here are the contract
the frontend codes against — see docs/RBAC_CLIENT_CONTRACT.md.
"""

import pytest
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from tenancy.models import Organization, Project
from user.db.repository.permission_repo import PermissionRepository
from user.models import UserProfile


@pytest.fixture
def role(db):
    group = Group.objects.create(name="viewer")
    permission, _ = Permission.objects.get_or_create(
        codename="user_can_view",
        content_type=ContentType.objects.get_for_model(UserProfile),
        defaults={"name": "Can view user list and profiles"},
    )
    group.permissions.add(permission)
    return group


@pytest.mark.django_db
class TestMeScopeDescriptor:
    def test_permissions_stay_a_flat_list(self, api_client, make_user, role):
        """
        The compatibility guarantee: one role means one permission list, so
        every existing `permissions.includes(...)` check keeps working
        regardless of scope.
        """
        user = make_user(username="m1", email="m1@example.com")
        PermissionRepository().assign_role_to_user(user.id, role.id)
        api_client.force_authenticate(user=user)

        data = api_client.get(reverse("user-me")).data

        assert data["permissions"] == ["user_can_view"]

    def test_scope_is_null_for_a_global_role(self, api_client, make_user, role):
        user = make_user(username="m2", email="m2@example.com")
        PermissionRepository().assign_role_to_user(user.id, role.id)
        api_client.force_authenticate(user=user)

        assert api_client.get(reverse("user-me")).data["scope"] is None

    def test_scope_is_null_for_a_user_with_no_role(self, api_client, make_user):
        user = make_user(username="m3", email="m3@example.com")
        api_client.force_authenticate(user=user)

        assert api_client.get(reverse("user-me")).data["scope"] is None

    def test_organization_assignment_is_reported_as_is(self, api_client, make_user, role):
        org = Organization.objects.create(name="Acme")
        user = make_user(username="m4", email="m4@example.com")
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=org.id
        )
        api_client.force_authenticate(user=user)

        scope = api_client.get(reverse("user-me")).data["scope"]

        assert scope == {"scope_type": "organization", "scope_id": org.id}

    def test_project_assignment_is_reported_as_is(self, api_client, make_user, role):
        """
        No parent_id to derive: unlike the old ScopeNode hierarchy, a
        project-assigned user's organization is not implied by this response
        at all — the client fetches GET /projects/{id}/ if it needs that.
        """
        org = Organization.objects.create(name="Acme")
        project = Project.objects.create(organization=org, name="Website")
        user = make_user(username="m5", email="m5@example.com")
        PermissionRepository().assign_role_to_user(
            user.id, role.id, scope_type="project", scope_id=project.id
        )
        api_client.force_authenticate(user=user)

        scope = api_client.get(reverse("user-me")).data["scope"]

        assert scope == {"scope_type": "project", "scope_id": project.id}


@pytest.mark.django_db
class TestSuperuserFlagExposure:
    """is_superuser is self-disclosure on /me, not a field on other people.

    It used to sit in UserProfileSerializer.Meta.fields, which also backs the
    user *detail* endpoint — gated only by user_can_view. Any holder of that
    permission could therefore enumerate which accounts are superusers.
    """

    def test_me_still_reports_own_superuser_flag(self, api_client, make_user):
        admin = make_user(username="su1", email="su1@example.com")
        admin.is_superuser = True
        admin.save(update_fields=["is_superuser"])
        api_client.force_authenticate(user=admin)

        response = api_client.get(reverse("user-me"))

        assert response.status_code == 200
        assert response.data["is_superuser"] is True

    def test_me_reports_false_for_ordinary_user(self, api_client, make_user):
        user = make_user(username="su2", email="su2@example.com")
        api_client.force_authenticate(user=user)

        response = api_client.get(reverse("user-me"))

        assert response.status_code == 200
        assert response.data["is_superuser"] is False

    def test_user_detail_does_not_leak_superuser_flag(self, api_client, make_user, role):
        """A user_can_view holder must not be able to tell superusers apart."""
        target = make_user(username="su3", email="su3@example.com")
        target.is_superuser = True
        target.save(update_fields=["is_superuser"])
        viewer = make_user(username="su4", email="su4@example.com")
        PermissionRepository().assign_role_to_user(viewer.id, role.id)
        api_client.force_authenticate(user=viewer)

        response = api_client.get(reverse("user-detail", kwargs={"pk": target.id}))

        assert response.status_code == 200
        assert "is_superuser" not in response.data
