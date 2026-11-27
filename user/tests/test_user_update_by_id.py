"""
Sanity suite for PATCH /user/user-edit/<id>/ (update_user_by_id) —
owner OR superuser OR 'user_can_update' permission, added alongside the
existing self-only update_profile.
"""

import pytest
from django.contrib.auth.models import Permission, User
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from rest_framework.test import APIClient

from user.models import UserProfile


@pytest.fixture
def grant_user_can_update():
    def _grant(user):
        content_type = ContentType.objects.get_for_model(UserProfile)
        permission, _ = Permission.objects.get_or_create(
            codename="user_can_update",
            content_type=content_type,
            defaults={"name": "Can update user profiles"},
        )
        user.user_permissions.add(permission)

    return _grant


@pytest.mark.django_db
class TestUpdateUserById:
    def test_owner_can_update_own_profile_via_id_route(self, make_user):
        user = make_user(username="owner1")
        client = APIClient()
        client.force_authenticate(user=user)

        response = client.patch(
            reverse("user-detail", kwargs={"pk": user.id}), {"first_name": "Changed"}
        )
        assert response.status_code == 200
        assert response.data["first_name"] == "Changed"

    def test_other_user_without_permission_is_forbidden(self, make_user):
        actor = make_user(username="actor1")
        target = make_user(username="target1")
        client = APIClient()
        client.force_authenticate(user=actor)

        response = client.patch(
            reverse("user-detail", kwargs={"pk": target.id}), {"first_name": "Hacked"}
        )
        assert response.status_code == 403
        target_profile = UserProfile.objects.get(user=target)
        assert target_profile.first_name != "Hacked"

    def test_user_with_permission_can_update_others(self, make_user, grant_user_can_update):
        actor = make_user(username="actor2")
        grant_user_can_update(actor)
        target = make_user(username="target2")
        client = APIClient()
        client.force_authenticate(user=actor)

        response = client.patch(
            reverse("user-detail", kwargs={"pk": target.id}), {"first_name": "AdminEdited"}
        )
        assert response.status_code == 200
        assert response.data["first_name"] == "AdminEdited"

    def test_superuser_can_update_any_user(self, make_user):
        admin = User.objects.create_superuser(
            username="superadmin", email="superadmin@example.com", password="Super@1234"
        )
        target = make_user(username="target3")
        client = APIClient()
        client.force_authenticate(user=admin)

        response = client.patch(
            reverse("user-detail", kwargs={"pk": target.id}), {"first_name": "SuperEdited"}
        )
        assert response.status_code == 200
        assert response.data["first_name"] == "SuperEdited"

    def test_unauthenticated_returns_401(self, make_user):
        target = make_user(username="target4")
        client = APIClient()

        response = client.patch(
            reverse("user-detail", kwargs={"pk": target.id}), {"first_name": "Nope"}
        )
        assert response.status_code == 401
