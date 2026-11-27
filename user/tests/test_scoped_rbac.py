"""
The scoped-RBAC engine: has_perm() unconditionally, plus the scope gate
(user/services/scope_access.can_access) exercised end-to-end through
PermissionRepository.assign_role_to_user and the Groups sync.

There is no RBAC_SCOPE_MODE any more and no X-Scope-Id header — scope, when it
matters, comes from the URL (see common/decorators/permission_decorator.py's
scope=/scope_from_url=, exercised through real requests in
tenancy/tests/test_organization_scope.py). This file covers the engine
directly: PermissionRepository.user_has_permission (always has_perm(), no
scope argument), assign/remove and the Groups sync, and can_access's rules.
"""

import pytest
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType

from tenancy.models import Organization, Project
from user.db.repository.permission_repo import PermissionRepository
from user.models import UserProfile, UserRole
from user.services.scope_access import can_access

PERM = "user_can_view"


@pytest.fixture
def repo():
    return PermissionRepository()


@pytest.fixture
def role_with_perm(db):
    """A role that grants PERM, i.e. one that passes has_perm()."""

    def _make(name="org_admin"):
        group = Group.objects.create(name=name)
        permission, _ = Permission.objects.get_or_create(
            codename=PERM,
            content_type=ContentType.objects.get_for_model(UserProfile),
            defaults={"name": "Can view user list and profiles"},
        )
        group.permissions.add(permission)
        return group

    return _make


@pytest.fixture
def hierarchy(db):
    """
    Two organizations, two projects under the first:

        org_a          org_b
        ├── project_a1
        └── project_a2
    """
    org_a = Organization.objects.create(name="Org A")
    org_b = Organization.objects.create(name="Org B")
    project_a1 = Project.objects.create(organization=org_a, name="A1")
    project_a2 = Project.objects.create(organization=org_a, name="A2")
    return {"org_a": org_a, "org_b": org_b, "project_a1": project_a1, "project_a2": project_a2}


class TestUserHasPermissionIsScopeless:
    """
    user_has_permission never sees a scope — it is has_perm() and the
    superuser bypass, full stop. This is the regression gate for every fork:
    it must behave exactly as it did before scoping existed.
    """

    def test_role_grants_permission(self, repo, make_user, role_with_perm):
        user = make_user(username="g1", email="g1@example.com")
        repo.assign_role_to_user(user.id, role_with_perm().id)

        assert repo.user_has_permission(user.id, PERM) is True

    def test_no_role_denies(self, repo, make_user):
        user = make_user(username="g3", email="g3@example.com")

        assert repo.user_has_permission(user.id, PERM) is False

    def test_superuser_passes_with_no_role_at_all(self, repo, make_user):
        user = make_user(username="su", email="su@example.com")
        user.is_superuser = True
        user.save(update_fields=["is_superuser"])

        assert repo.user_has_permission(user.id, PERM) is True


class TestScopeGate:
    """can_access, given a real UserRole and a real tenancy model."""

    def test_role_at_own_entity_is_granted(self, repo, make_user, role_with_perm, hierarchy):
        user = make_user(username="s1", email="s1@example.com")
        repo.assign_role_to_user(
            user.id, role_with_perm().id, scope_type="organization", scope_id=hierarchy["org_a"].id
        )
        role = UserRole.objects.get(user=user)

        assert can_access(role, Organization, hierarchy["org_a"].id) is True

    def test_org_role_reaches_its_projects(self, repo, make_user, role_with_perm, hierarchy):
        """
        The payoff of resolving through RBAC_SCOPE_MODELS at check time: one
        organization-scoped row covers every project under it, with no
        per-project assignment.
        """
        user = make_user(username="s2", email="s2@example.com")
        repo.assign_role_to_user(
            user.id, role_with_perm().id, scope_type="organization", scope_id=hierarchy["org_a"].id
        )
        role = UserRole.objects.get(user=user)

        assert can_access(role, Project, hierarchy["project_a1"].id) is True
        assert can_access(role, Project, hierarchy["project_a2"].id) is True

    def test_project_role_does_not_reach_its_own_organization(
        self, repo, make_user, role_with_perm, hierarchy
    ):
        """A leaf-scoped role does not reach upward — reachability is convention, not a walk."""
        user = make_user(username="s3", email="s3@example.com")
        repo.assign_role_to_user(
            user.id, role_with_perm().id, scope_type="project", scope_id=hierarchy["project_a1"].id
        )
        role = UserRole.objects.get(user=user)

        assert can_access(role, Organization, hierarchy["org_a"].id) is False

    def test_project_role_does_not_reach_a_sibling_project(
        self, repo, make_user, role_with_perm, hierarchy
    ):
        user = make_user(username="s4", email="s4@example.com")
        repo.assign_role_to_user(
            user.id, role_with_perm().id, scope_type="project", scope_id=hierarchy["project_a1"].id
        )
        role = UserRole.objects.get(user=user)

        assert can_access(role, Project, hierarchy["project_a2"].id) is False

    def test_unrelated_organization_is_denied(self, repo, make_user, role_with_perm, hierarchy):
        """Cross-tenant isolation: the whole reason scope is checked at all."""
        user = make_user(username="s5", email="s5@example.com")
        repo.assign_role_to_user(
            user.id, role_with_perm().id, scope_type="organization", scope_id=hierarchy["org_a"].id
        )
        role = UserRole.objects.get(user=user)

        assert can_access(role, Organization, hierarchy["org_b"].id) is False

    def test_global_role_reaches_anything(self, repo, make_user, role_with_perm, hierarchy):
        user = make_user(username="s7", email="s7@example.com")
        repo.assign_role_to_user(user.id, role_with_perm().id)
        role = UserRole.objects.get(user=user)

        assert can_access(role, Organization, hierarchy["org_a"].id) is True
        assert can_access(role, Project, hierarchy["project_a1"].id) is True

    def test_unknown_resource_id_denies_rather_than_raising(
        self, repo, make_user, role_with_perm, hierarchy
    ):
        user = make_user(username="s8", email="s8@example.com")
        repo.assign_role_to_user(
            user.id, role_with_perm().id, scope_type="organization", scope_id=hierarchy["org_a"].id
        )
        role = UserRole.objects.get(user=user)

        assert can_access(role, Project, 999_999) is False

    def test_no_role_is_denied(self):
        assert can_access(None, Organization, 1) is False

    def test_stale_scope_type_denies_rather_than_raising(self, make_user, role_with_perm):
        """
        A role naming a scope_type no longer in RBAC_SCOPE_MODELS fails closed.

        Built directly via the ORM, bypassing assign_role_to_user's existence
        validation — this simulates a role assigned before "campaign" was
        removed from the registry (or never added), which validation at
        assignment time cannot prevent for an *existing* row.
        """
        user = make_user(username="s9", email="s9@example.com")
        role = UserRole.objects.create(
            user=user, role=role_with_perm(), scope_type="campaign", scope_id=1
        )

        assert can_access(role, Organization, 1) is False


class TestGroupsSync:
    """
    The invariant the whole design leans on: user.groups always mirrors the one
    role in UserRole. has_perm() reads groups and never reads UserRole, so if
    these drift, the permission check silently disagrees with the assignment.
    """

    def test_assign_writes_both_stores(self, repo, make_user, role_with_perm):
        user = make_user(username="sync1", email="sync1@example.com")
        role = role_with_perm()

        assert repo.assign_role_to_user(user.id, role.id) is True

        assert UserRole.objects.filter(user=user, role=role).exists()
        assert list(user.groups.values_list("id", flat=True)) == [role.id]

    def test_reassigning_replaces_rather_than_accumulates(self, repo, make_user, role_with_perm):
        user = make_user(username="sync2", email="sync2@example.com")
        first = role_with_perm("first_role")
        second = role_with_perm("second_role")

        repo.assign_role_to_user(user.id, first.id)
        repo.assign_role_to_user(user.id, second.id)

        assert UserRole.objects.filter(user=user).count() == 1
        assert UserRole.objects.get(user=user).role_id == second.id
        assert list(user.groups.values_list("id", flat=True)) == [second.id]

    def test_remove_clears_both_stores(self, repo, make_user, role_with_perm):
        user = make_user(username="sync3", email="sync3@example.com")
        role = role_with_perm()
        repo.assign_role_to_user(user.id, role.id)

        assert repo.remove_role_from_user(user.id, role.id) is True

        assert not UserRole.objects.filter(user=user).exists()
        assert user.groups.count() == 0

    def test_permission_is_revoked_immediately_after_removal(self, repo, make_user, role_with_perm):
        user = make_user(username="sync4", email="sync4@example.com")
        role = role_with_perm()
        repo.assign_role_to_user(user.id, role.id)
        assert repo.user_has_permission(user.id, PERM) is True

        repo.remove_role_from_user(user.id, role.id)

        assert repo.user_has_permission(user.id, PERM) is False

    def test_assigning_an_unknown_scope_entity_is_refused(self, repo, make_user, role_with_perm):
        """A dangling scope_id must not produce a half-written assignment."""
        user = make_user(username="sync5", email="sync5@example.com")

        assert (
            repo.assign_role_to_user(
                user.id, role_with_perm().id, scope_type="organization", scope_id=999_999
            )
            is False
        )
        assert not UserRole.objects.filter(user=user).exists()
        assert user.groups.count() == 0

    def test_assigning_an_unregistered_scope_type_is_refused(self, repo, make_user, role_with_perm):
        user = make_user(username="sync6", email="sync6@example.com")

        assert (
            repo.assign_role_to_user(
                user.id, role_with_perm().id, scope_type="campaign", scope_id=1
            )
            is False
        )
        assert not UserRole.objects.filter(user=user).exists()


class TestOneRolePerUser:
    def test_second_assignment_updates_the_same_row(self, repo, make_user, role_with_perm):
        user = make_user(username="one1", email="one1@example.com")
        repo.assign_role_to_user(user.id, role_with_perm("role_x").id)
        repo.assign_role_to_user(user.id, role_with_perm("role_y").id)

        assert UserRole.objects.filter(user=user).count() == 1

    def test_moving_scope_keeps_one_row(self, repo, make_user, role_with_perm, hierarchy):
        user = make_user(username="one2", email="one2@example.com")
        role = role_with_perm()
        repo.assign_role_to_user(
            user.id, role.id, scope_type="organization", scope_id=hierarchy["org_a"].id
        )
        repo.assign_role_to_user(
            user.id, role.id, scope_type="project", scope_id=hierarchy["project_a1"].id
        )

        rows = UserRole.objects.filter(user=user)
        assert rows.count() == 1
        assert rows.first().scope_id == hierarchy["project_a1"].id
        assert rows.first().scope_type == "project"


@pytest.mark.django_db(transaction=False)
class TestCheckConstraint:
    def test_global_scope_type_rejects_a_non_null_scope_id(self, db):
        from django.contrib.auth.models import User
        from django.db import IntegrityError

        user = User.objects.create_user(username="ck1", password="x")
        role = Group.objects.create(name="ck_role")

        with pytest.raises(IntegrityError):
            UserRole.objects.create(user=user, role=role, scope_type="global", scope_id=1)

    def test_non_global_scope_type_rejects_a_null_scope_id(self, db):
        from django.contrib.auth.models import User
        from django.db import IntegrityError

        user = User.objects.create_user(username="ck2", password="x")
        role = Group.objects.create(name="ck_role2")

        with pytest.raises(IntegrityError):
            UserRole.objects.create(user=user, role=role, scope_type="organization", scope_id=None)
