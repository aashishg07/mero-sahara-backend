"""
GET /activity-log/activity-log-me/ — own-activity feed. IsAuthenticated only,
no RBAC permission, and never takes user_id from query params: always forced
to request.user.id so a caller can't read someone else's history without
holding activity_log_can_view. See local_docs/plan_v3.md Part 5.
"""

import pytest
from django.contrib.auth.models import Permission, User
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from activity_log.services.activity_logger import create_log
from user.models import UserProfile


@pytest.fixture
def two_users(db):
    alice = User.objects.create_user(username="alice", email="alice@example.com", password="x")
    bob = User.objects.create_user(username="bob", email="bob@example.com", password="x")
    create_log(user=alice, action="login_user", current_data={"id": alice.id})
    create_log(user=bob, action="login_user", current_data={"id": bob.id})
    return alice, bob


@pytest.mark.django_db
class TestOwnActivityFeed:
    def test_unauthenticated_returns_401(self, api_client):
        response = api_client.get(reverse("activity-log-me"))
        assert response.status_code == 401

    def test_returns_only_own_entries(self, api_client, two_users):
        alice, bob = two_users
        api_client.force_authenticate(user=alice)

        response = api_client.get(reverse("activity-log-me"))
        assert response.status_code == 200
        results = response.data["results"]
        assert len(results) == 1
        assert all(entry["user_id"] == alice.id for entry in results)
        assert not any(entry["user_id"] == bob.id for entry in results)

    def test_no_rbac_permission_required(self, api_client, two_users):
        """A user with zero permissions still sees their own log."""
        alice, _ = two_users
        assert not alice.user_permissions.exists()
        api_client.force_authenticate(user=alice)

        response = api_client.get(reverse("activity-log-me"))
        assert response.status_code == 200

    def test_holding_activity_log_can_view_does_not_expose_other_users(self, api_client, two_users):
        """
        Even a caller who legitimately holds activity_log_can_view (and could
        see everyone via list_logs) gets only their own rows from this
        endpoint — user_id is never taken from the caller, by design.
        """
        alice, bob = two_users
        ct = ContentType.objects.get_for_model(UserProfile)
        perm, _ = Permission.objects.get_or_create(
            codename="activity_log_can_view",
            content_type=ct,
            defaults={"name": "Can view activity logs"},
        )
        alice.user_permissions.add(perm)
        api_client.force_authenticate(user=alice)

        response = api_client.get(reverse("activity-log-me"))
        assert response.status_code == 200
        assert all(entry["user_id"] == alice.id for entry in response.data["results"])
