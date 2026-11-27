"""Who is refused, on every RBAC endpoint.

The existing role/permission tests only exercised the superuser success path,
so nothing pinned the gates themselves. Two distinct tiers are being checked:

  - @require_permission("...") — grantable, so a role holding the codename passes
  - @require_superuser — the developer tier, deliberately NOT grantable, because
    every codename is hardcoded into a decorator in source: minting one at
    runtime gates nothing, and renaming one silently breaks its endpoint

That second distinction is the one worth a test. Granting every permission in
the system must still not open the superuser-only endpoints.
"""

import pytest
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from user.db.repository.permission_repo import PermissionRepository
from user.models import UserProfile


@pytest.fixture
def content_type(db):
    return ContentType.objects.get_for_model(UserProfile)


@pytest.fixture
def a_permission(db, content_type):
    permission, _ = Permission.objects.get_or_create(
        codename="user_can_view",
        content_type=content_type,
        defaults={"name": "Can view users"},
    )
    return permission


@pytest.fixture
def all_permissions_role(db, content_type):
    """A role granting every permission codename the boilerplate defines.

    Used to prove the superuser tier is not reachable by accumulating grants.
    """
    group = Group.objects.create(name="everything")
    codenames = [
        "permission_can_view",
        "role_can_create",
        "role_can_view",
        "role_can_update",
        "role_can_delete",
        "role_can_assign",
        "role_can_remove",
        "user_can_view",
    ]
    for codename in codenames:
        permission, _ = Permission.objects.get_or_create(
            codename=codename, content_type=content_type, defaults={"name": codename}
        )
        group.permissions.add(permission)
    return group


@pytest.fixture
def viewer_role(db, content_type):
    group = Group.objects.create(name="perm-viewer")
    permission, _ = Permission.objects.get_or_create(
        codename="permission_can_view",
        content_type=content_type,
        defaults={"name": "Can view permissions"},
    )
    group.permissions.add(permission)
    return group


def _urls(permission_id, role_id):
    return {
        "permission_list": ("get", reverse("permission-list"), None),
        "permission_detail": (
            "get",
            reverse("permission-detail", kwargs={"pk": permission_id}),
            None,
        ),
        "role_list": ("get", reverse("role-list"), None),
        "role_add": ("post", reverse("role-list"), {"name": "X", "description": "Y"}),
        "role_detail": ("get", reverse("role-detail", kwargs={"pk": role_id}), None),
        "role_delete": ("delete", reverse("role-detail", kwargs={"pk": role_id}), None),
    }


@pytest.mark.django_db
class TestUnauthenticatedIsRefused:
    def test_every_rbac_endpoint_returns_401(self, api_client, a_permission, viewer_role):
        for name, (method, url, body) in _urls(a_permission.id, viewer_role.id).items():
            response = (
                getattr(api_client, method)(url, body) if body else getattr(api_client, method)(url)
            )
            assert response.status_code == 401, f"{name} allowed an anonymous caller"


@pytest.mark.django_db
class TestPermissionlessUserIsRefused:
    def test_every_rbac_endpoint_returns_403(
        self, api_client, make_user, a_permission, viewer_role
    ):
        user = make_user(username="norbac", email="norbac@example.com")
        api_client.force_authenticate(user=user)

        for name, (method, url, body) in _urls(a_permission.id, viewer_role.id).items():
            response = (
                getattr(api_client, method)(url, body) if body else getattr(api_client, method)(url)
            )
            assert response.status_code == 403, f"{name} allowed a caller with no role"


@pytest.mark.django_db
class TestSuperuserTierIsNotGrantable:
    """@require_superuser must not be satisfiable by any accumulation of grants."""

    def _as_all_permissions_user(self, api_client, make_user, all_permissions_role):
        user = make_user(username="allperms", email="allperms@example.com")
        PermissionRepository().assign_role_to_user(user.id, all_permissions_role.id)
        api_client.force_authenticate(user=user)
        return user

    def test_create_permission_still_forbidden(self, api_client, make_user, all_permissions_role):
        self._as_all_permissions_user(api_client, make_user, all_permissions_role)

        response = api_client.post(
            reverse("permission-list"),
            {"code": "sneaky_can_escalate", "description": "nope"},
        )

        assert response.status_code == 403
        assert not Permission.objects.filter(codename="sneaky_can_escalate").exists()

    def test_update_permission_still_forbidden(
        self, api_client, make_user, all_permissions_role, a_permission
    ):
        self._as_all_permissions_user(api_client, make_user, all_permissions_role)

        response = api_client.put(
            reverse("permission-detail", kwargs={"pk": a_permission.id}),
            {"description": "renamed"},
        )

        assert response.status_code == 403

    def test_delete_permission_still_forbidden(
        self, api_client, make_user, all_permissions_role, a_permission
    ):
        self._as_all_permissions_user(api_client, make_user, all_permissions_role)

        response = api_client.delete(reverse("permission-detail", kwargs={"pk": a_permission.id}))

        assert response.status_code == 403
        assert Permission.objects.filter(id=a_permission.id).exists()

    def test_403_body_matches_the_rest_of_the_api(
        self, api_client, make_user, all_permissions_role
    ):
        """require_superuser is a decorator returning APIResponse.forbidden, not
        a DRF BasePermission — a BasePermission would emit DRF's own error shape
        instead of this API's."""
        self._as_all_permissions_user(api_client, make_user, all_permissions_role)

        response = api_client.post(
            reverse("permission-list"), {"code": "x_can_y", "description": "z"}
        )

        assert response.status_code == 403
        assert "message" in response.data


@pytest.mark.django_db
class TestGrantedPermissionIsSufficient:
    def test_permission_can_view_opens_the_list(self, api_client, make_user, viewer_role):
        user = make_user(username="permviewer", email="permviewer@example.com")
        PermissionRepository().assign_role_to_user(user.id, viewer_role.id)
        api_client.force_authenticate(user=user)

        response = api_client.get(reverse("permission-list"))

        assert response.status_code == 200

    def test_permission_can_view_does_not_open_role_creation(
        self, api_client, make_user, viewer_role
    ):
        user = make_user(username="permviewer2", email="permviewer2@example.com")
        PermissionRepository().assign_role_to_user(user.id, viewer_role.id)
        api_client.force_authenticate(user=user)

        response = api_client.post(reverse("role-list"), {"name": "N", "description": "D"})

        assert response.status_code == 403
