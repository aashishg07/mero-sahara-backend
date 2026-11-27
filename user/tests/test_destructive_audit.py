"""Destructive operations must leave an audit trail.

Soft delete, restore, hard delete, role deletion and role revocation all ran
without a create_log() call, while their non-destructive neighbours
(deactivate/activate, assign_to_user) logged normally. hard_delete in
particular is irreversible and GDPR-relevant, so an unlogged one is
unreconstructable after the fact.
"""

import pytest
from django.contrib.auth.models import Group, User
from django.urls import reverse

from activity_log.models import ActivityLog
from user.models import UserProfile


@pytest.fixture
def admin(db):
    return User.objects.create_superuser(
        username="auditadmin", email="auditadmin@example.com", password="x"
    )


@pytest.fixture
def target(db):
    user = User.objects.create_user(
        username="audittarget", email="audittarget@example.com", password="x"
    )
    UserProfile.objects.get_or_create(user=user, defaults={"username": user.username})
    return user


def _actions(user_id=None):
    qs = ActivityLog.objects.all()
    if user_id is not None:
        qs = qs.filter(user_id=user_id)
    return list(qs.values_list("action", flat=True))


@pytest.mark.django_db
class TestUserLifecycleAudit:
    def test_soft_delete_is_logged_with_before_state(self, api_client, admin, target):
        api_client.force_authenticate(user=admin)

        response = api_client.delete(reverse("user-detail", kwargs={"pk": target.id}))

        assert response.status_code == 204
        entry = ActivityLog.objects.get(action="delete_user")
        assert entry.user_id == admin.id
        assert entry.before_data is not None
        assert entry.current_data["user_id"] == target.id

    def test_restore_is_logged(self, api_client, admin, target):
        UserProfile.objects.filter(user=target).update(is_deleted=True)
        User.objects.filter(id=target.id).update(is_active=False)
        api_client.force_authenticate(user=admin)

        response = api_client.post(reverse("user-restore", kwargs={"pk": target.id}))

        assert response.status_code == 200
        assert "restore_user" in _actions(admin.id)

    def test_hard_delete_is_logged_before_the_row_disappears(self, api_client, admin, target):
        api_client.force_authenticate(user=admin)
        target_id = target.id

        response = api_client.delete(reverse("user-hard-delete", kwargs={"pk": target_id}))

        assert response.status_code == 204
        assert not User.objects.filter(id=target_id).exists()
        entry = ActivityLog.objects.get(action="hard_delete_user")
        # The log outlives the user it describes; the FK is SET_NULL.
        assert entry.before_data is not None
        assert entry.before_data["user_id"] == target_id


@pytest.mark.django_db
class TestRoleAudit:
    def test_delete_role_is_logged_with_before_state(self, api_client, admin):
        role = Group.objects.create(name="AuditDoomed")
        api_client.force_authenticate(user=admin)

        response = api_client.delete(reverse("role-detail", kwargs={"pk": role.id}))

        assert response.status_code == 204
        entry = ActivityLog.objects.get(action="delete_role")
        assert entry.before_data["name"] == "AuditDoomed"

    def test_role_revocation_is_logged_like_assignment(self, api_client, admin, target):
        role = Group.objects.create(name="AuditRevoked")
        api_client.force_authenticate(user=admin)
        assign = api_client.post(
            reverse("role-assign-user"), {"user_id": target.id, "role_id": role.id}
        )
        assert assign.status_code == 200

        response = api_client.post(
            reverse("role-remove-user"), {"user_id": target.id, "role_id": role.id}
        )

        assert response.status_code == 200
        actions = _actions(admin.id)
        assert "assign_role" in actions
        assert "remove_role" in actions
