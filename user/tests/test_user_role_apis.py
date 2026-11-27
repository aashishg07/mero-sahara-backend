"""HTTP coverage for UserRoleViewSet — previously zero.

All four endpoints are RBAC-gated and one of them carries a
privilege-escalation guard, so "no tests at all" was the largest single gap in
the suite. Covers authentication, authorization, the self-assignment block, and
the exact-match-not-reachability contract the query endpoints promise.
"""

import pytest
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from tenancy.models import Organization, Project
from user.db.repository.permission_repo import PermissionRepository
from user.models import UserProfile, UserRole


def _perm(codename):
    permission, _ = Permission.objects.get_or_create(
        codename=codename,
        content_type=ContentType.objects.get_for_model(UserProfile),
        defaults={"name": codename.replace("_", " ")},
    )
    return permission


@pytest.fixture
def role_admin_group(db):
    """A role that may assign, remove and view roles."""
    group = Group.objects.create(name="role-admin")
    group.permissions.add(
        _perm("role_can_assign"), _perm("role_can_remove"), _perm("role_can_view")
    )
    return group


@pytest.fixture
def plain_role(db):
    return Group.objects.create(name="plain-role")


@pytest.fixture
def org(db):
    return Organization.objects.create(name="Acme")


@pytest.fixture
def project(db, org):
    return Project.objects.create(name="Apollo", organization=org)


@pytest.mark.django_db
class TestAssignRoleAuth:
    def test_unauthenticated_returns_401(self, api_client, make_user, plain_role):
        target = make_user(username="ura1", email="ura1@example.com")

        response = api_client.post(
            reverse("user-role-assign"), {"user_id": target.id, "role_id": plain_role.id}
        )

        assert response.status_code == 401

    def test_without_role_can_assign_returns_403(self, api_client, make_user, plain_role):
        actor = make_user(username="ura2", email="ura2@example.com")
        target = make_user(username="ura3", email="ura3@example.com")
        api_client.force_authenticate(user=actor)

        response = api_client.post(
            reverse("user-role-assign"), {"user_id": target.id, "role_id": plain_role.id}
        )

        assert response.status_code == 403
        assert not UserRole.objects.filter(user_id=target.id).exists()

    def test_holder_of_role_can_assign_succeeds(
        self, api_client, make_user, role_admin_group, plain_role
    ):
        actor = make_user(username="ura4", email="ura4@example.com")
        target = make_user(username="ura5", email="ura5@example.com")
        PermissionRepository().assign_role_to_user(actor.id, role_admin_group.id)
        api_client.force_authenticate(user=actor)

        response = api_client.post(
            reverse("user-role-assign"), {"user_id": target.id, "role_id": plain_role.id}
        )

        assert response.status_code == 201
        assert UserRole.objects.get(user_id=target.id).role_id == plain_role.id
        # The whole point of the sync: has_perm reads groups, not UserRole.
        assert target.groups.filter(id=plain_role.id).exists()


@pytest.mark.django_db
class TestSelfAssignmentIsBlocked:
    """role_can_assign must not be a self-escalation primitive."""

    def test_assigning_to_self_returns_403(
        self, api_client, make_user, role_admin_group, plain_role
    ):
        actor = make_user(username="ura6", email="ura6@example.com")
        PermissionRepository().assign_role_to_user(actor.id, role_admin_group.id)
        api_client.force_authenticate(user=actor)

        response = api_client.post(
            reverse("user-role-assign"), {"user_id": actor.id, "role_id": plain_role.id}
        )

        assert response.status_code == 403
        assert UserRole.objects.get(user_id=actor.id).role_id == role_admin_group.id

    def test_superuser_may_assign_to_self(self, api_client, make_user, plain_role):
        admin = make_user(username="ura7", email="ura7@example.com")
        admin.is_superuser = True
        admin.save(update_fields=["is_superuser"])
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            reverse("user-role-assign"), {"user_id": admin.id, "role_id": plain_role.id}
        )

        assert response.status_code == 201


@pytest.mark.django_db
class TestAssignRoleValidation:
    def test_unknown_user_returns_404(self, api_client, make_user, plain_role):
        admin = make_user(username="ura8", email="ura8@example.com")
        admin.is_superuser = True
        admin.save(update_fields=["is_superuser"])
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            reverse("user-role-assign"), {"user_id": 999999, "role_id": plain_role.id}
        )

        assert response.status_code == 404

    def test_scope_id_naming_a_missing_entity_returns_404(self, api_client, make_user, plain_role):
        admin = make_user(username="ura9", email="ura9@example.com")
        admin.is_superuser = True
        admin.save(update_fields=["is_superuser"])
        target = make_user(username="ura10", email="ura10@example.com")
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            reverse("user-role-assign"),
            {
                "user_id": target.id,
                "role_id": plain_role.id,
                "scope_type": "organization",
                "scope_id": 999999,
            },
        )

        assert response.status_code == 404

    def test_reassigning_the_same_role_at_the_same_scope_returns_409(
        self, api_client, make_user, plain_role, org
    ):
        admin = make_user(username="ura11", email="ura11@example.com")
        admin.is_superuser = True
        admin.save(update_fields=["is_superuser"])
        target = make_user(username="ura12", email="ura12@example.com")
        api_client.force_authenticate(user=admin)
        payload = {
            "user_id": target.id,
            "role_id": plain_role.id,
            "scope_type": "organization",
            "scope_id": org.id,
        }
        assert api_client.post(reverse("user-role-assign"), payload).status_code == 201

        response = api_client.post(reverse("user-role-assign"), payload)

        assert response.status_code == 409

    def test_assigning_a_different_role_replaces_rather_than_adds(
        self, api_client, make_user, plain_role, role_admin_group
    ):
        """One role per user is structural — UserRole.user is a OneToOneField."""
        admin = make_user(username="ura13", email="ura13@example.com")
        admin.is_superuser = True
        admin.save(update_fields=["is_superuser"])
        target = make_user(username="ura14", email="ura14@example.com")
        api_client.force_authenticate(user=admin)

        api_client.post(
            reverse("user-role-assign"), {"user_id": target.id, "role_id": plain_role.id}
        )
        api_client.post(
            reverse("user-role-assign"), {"user_id": target.id, "role_id": role_admin_group.id}
        )

        assert UserRole.objects.filter(user_id=target.id).count() == 1
        assert UserRole.objects.get(user_id=target.id).role_id == role_admin_group.id
        # .set() not .add(): a stray membership would grant unknown permissions.
        assert list(target.groups.values_list("id", flat=True)) == [role_admin_group.id]


@pytest.mark.django_db
class TestRemoveRole:
    def test_unauthenticated_returns_401(self, api_client, make_user, plain_role):
        target = make_user(username="urr1", email="urr1@example.com")

        response = api_client.post(
            reverse("user-role-remove"), {"user_id": target.id, "role_id": plain_role.id}
        )

        assert response.status_code == 401

    def test_without_permission_returns_403(self, api_client, make_user, plain_role):
        actor = make_user(username="urr2", email="urr2@example.com")
        target = make_user(username="urr3", email="urr3@example.com")
        api_client.force_authenticate(user=actor)

        response = api_client.post(
            reverse("user-role-remove"), {"user_id": target.id, "role_id": plain_role.id}
        )

        assert response.status_code == 403

    def test_removing_an_assignment_clears_the_row(self, api_client, make_user, plain_role):
        admin = make_user(username="urr4", email="urr4@example.com")
        admin.is_superuser = True
        admin.save(update_fields=["is_superuser"])
        target = make_user(username="urr5", email="urr5@example.com")
        PermissionRepository().assign_role_to_user(target.id, plain_role.id)
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            reverse("user-role-remove"), {"user_id": target.id, "role_id": plain_role.id}
        )

        assert response.status_code in (200, 204)
        assert not UserRole.objects.filter(user_id=target.id).exists()


@pytest.mark.django_db
class TestScopeQueries:
    def test_in_scope_requires_authentication(self, api_client, make_user):
        target = make_user(username="urq1", email="urq1@example.com")

        response = api_client.get(reverse("user-role-in-scope", kwargs={"pk": target.id}))

        assert response.status_code == 401

    def test_in_scope_requires_role_can_view(self, api_client, make_user):
        actor = make_user(username="urq2", email="urq2@example.com")
        api_client.force_authenticate(user=actor)

        response = api_client.get(reverse("user-role-in-scope", kwargs={"pk": actor.id}))

        assert response.status_code == 403

    def test_non_integer_scope_id_returns_400(self, api_client, make_user, role_admin_group):
        actor = make_user(username="urq3", email="urq3@example.com")
        PermissionRepository().assign_role_to_user(actor.id, role_admin_group.id)
        api_client.force_authenticate(user=actor)

        response = api_client.get(
            reverse("user-role-in-scope", kwargs={"pk": actor.id}),
            {"scope_type": "organization", "scope_id": "not-a-number"},
        )

        assert response.status_code == 400

    def test_in_scope_is_exact_match_not_reachability(
        self, api_client, make_user, role_admin_group, plain_role, org, project
    ):
        """An org-scoped role can act on the org's projects, but this endpoint
        answers "assigned here", not "may act here"."""
        actor = make_user(username="urq4", email="urq4@example.com")
        PermissionRepository().assign_role_to_user(actor.id, role_admin_group.id)
        target = make_user(username="urq5", email="urq5@example.com")
        PermissionRepository().assign_role_to_user(
            target.id, plain_role.id, scope_type="organization", scope_id=org.id
        )
        api_client.force_authenticate(user=actor)
        url = reverse("user-role-in-scope", kwargs={"pk": target.id})

        at_org = api_client.get(url, {"scope_type": "organization", "scope_id": org.id})
        at_project = api_client.get(url, {"scope_type": "project", "scope_id": project.id})

        assert len(at_org.data["roles"]) == 1
        assert at_project.data["roles"] == []

    def test_scope_users_lists_direct_assignments_only(
        self, api_client, make_user, role_admin_group, plain_role, org, project
    ):
        actor = make_user(username="urq6", email="urq6@example.com")
        PermissionRepository().assign_role_to_user(actor.id, role_admin_group.id)
        target = make_user(username="urq7", email="urq7@example.com")
        PermissionRepository().assign_role_to_user(
            target.id, plain_role.id, scope_type="organization", scope_id=org.id
        )
        api_client.force_authenticate(user=actor)

        at_org = api_client.get(
            reverse("user-role-scope-users"), {"scope_type": "organization", "scope_id": org.id}
        )
        at_project = api_client.get(
            reverse("user-role-scope-users"), {"scope_type": "project", "scope_id": project.id}
        )

        assert at_org.status_code == 200
        assert any(row["user_id"] == target.id for row in at_org.data["users"])
        assert at_project.data["users"] == []

    def test_scope_users_requires_role_can_view(self, api_client, make_user):
        actor = make_user(username="urq8", email="urq8@example.com")
        api_client.force_authenticate(user=actor)

        response = api_client.get(reverse("user-role-scope-users"))

        assert response.status_code == 403
