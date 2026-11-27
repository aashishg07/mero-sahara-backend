"""
hard_delete now gates on the RBAC permission user_can_hard_delete instead of
an inline `if not request.user.is_superuser` check — see
local_docs/plan_v3.md Part 4. Superusers still pass automatically
(PermissionRepository.is_superuser short-circuits every RBAC check), and the
permission is grantable to a non-superuser role.
"""

import pytest
from django.contrib.auth.models import Permission, User
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from user.models import UserProfile


@pytest.fixture
def hard_delete_permission():
    ct = ContentType.objects.get_for_model(UserProfile)
    perm, _ = Permission.objects.get_or_create(
        codename="user_can_hard_delete",
        content_type=ct,
        defaults={"name": "Can permanently delete users (irreversible)"},
    )
    return perm


@pytest.fixture
def target_user(make_user):
    """The account being hard-deleted."""
    return make_user(username="doomed", email="doomed@example.com")


@pytest.mark.django_db
class TestHardDeletePermission:
    def test_unauthenticated_returns_401(self, api_client, target_user):
        response = api_client.delete(reverse("user-hard-delete", kwargs={"pk": target_user.id}))
        assert response.status_code == 401
        assert User.objects.filter(id=target_user.id).exists()

    def test_authenticated_without_permission_returns_403(self, api_client, make_user, target_user):
        actor = make_user(username="nopermission", email="nopermission@example.com")
        api_client.force_authenticate(user=actor)

        response = api_client.delete(reverse("user-hard-delete", kwargs={"pk": target_user.id}))
        assert response.status_code == 403
        assert User.objects.filter(id=target_user.id).exists()

    def test_permission_holder_can_hard_delete(
        self, api_client, make_user, target_user, hard_delete_permission
    ):
        actor = make_user(username="withpermission", email="withpermission@example.com")
        actor.user_permissions.add(hard_delete_permission)
        api_client.force_authenticate(user=actor)

        response = api_client.delete(reverse("user-hard-delete", kwargs={"pk": target_user.id}))
        assert response.status_code == 204
        assert not User.objects.filter(id=target_user.id).exists()

    def test_superuser_can_hard_delete_without_explicit_grant(
        self, api_client, make_user, target_user
    ):
        """Superuser bypass — no user_can_hard_delete grant needed."""
        superuser = User.objects.create_superuser(
            username="root", email="root@example.com", password="Root@1234"
        )
        api_client.force_authenticate(user=superuser)

        response = api_client.delete(reverse("user-hard-delete", kwargs={"pk": target_user.id}))
        assert response.status_code == 204
        assert not User.objects.filter(id=target_user.id).exists()
