"""
Superuser IP restriction (local_docs/plan_v3.md Part 3) — enforced at four
points: both login endpoints, both refresh endpoints, and every subsequent
authenticated request via the JWT authentication classes. Non-superusers are
completely unaffected at every point. The Django-admin middleware has its
own test module: common/tests/test_admin_ip_restriction.py.

Uses the real DEFAULT_AUTHENTICATION_CLASSES (both registered together, no
auth_mode fixture) — same reasoning as TestAuthenticatorOrdering in
test_auth_apis.py: what's under test here only exists with both real classes
in place.
"""

import ipaddress

import pytest
from django.contrib.auth.models import User
from django.urls import reverse

PASSWORD = "Root@1234"
ON_NETWORK = "127.0.0.1"
OFF_NETWORK = "203.0.113.9"
ALLOWLIST = [ipaddress.ip_network("127.0.0.1/32")]


@pytest.fixture
def superuser(db):
    return User.objects.create_superuser(
        username="rootuser", email="root@example.com", password=PASSWORD
    )


@pytest.mark.django_db
class TestLoginIPRestriction:
    def test_cookie_login_rejected_off_allowlist(self, api_client, settings, superuser):
        settings.ALLOWED_SUPERUSER_IPS = ALLOWLIST
        response = api_client.post(
            reverse("auth:cookie-login"),
            {"identifier": superuser.username, "password": PASSWORD},
            REMOTE_ADDR=OFF_NETWORK,
        )
        assert response.status_code == 401
        assert settings.ACCESS_TOKEN_COOKIE not in response.cookies

    def test_cookie_login_allowed_on_allowlist(self, api_client, settings, superuser):
        settings.ALLOWED_SUPERUSER_IPS = ALLOWLIST
        response = api_client.post(
            reverse("auth:cookie-login"),
            {"identifier": superuser.username, "password": PASSWORD},
            REMOTE_ADDR=ON_NETWORK,
        )
        assert response.status_code == 200

    def test_token_login_rejected_off_allowlist(self, api_client, settings, superuser):
        settings.ALLOWED_SUPERUSER_IPS = ALLOWLIST
        response = api_client.post(
            reverse("auth:token-login"),
            {"username": superuser.username, "password": PASSWORD},
            REMOTE_ADDR=OFF_NETWORK,
        )
        assert response.status_code == 401

    def test_token_login_allowed_on_allowlist(self, api_client, settings, superuser):
        settings.ALLOWED_SUPERUSER_IPS = ALLOWLIST
        response = api_client.post(
            reverse("auth:token-login"),
            {"username": superuser.username, "password": PASSWORD},
            REMOTE_ADDR=ON_NETWORK,
        )
        assert response.status_code == 200
        assert "access" in response.data

    def test_non_superuser_unaffected_off_allowlist(self, api_client, settings, make_user):
        settings.ALLOWED_SUPERUSER_IPS = ALLOWLIST
        make_user(username="plainuser", password=PASSWORD)
        response = api_client.post(
            reverse("auth:token-login"),
            {"username": "plainuser", "password": PASSWORD},
            REMOTE_ADDR=OFF_NETWORK,
        )
        assert response.status_code == 200


@pytest.mark.django_db
class TestAuthenticatedRequestIPRestriction:
    """The JWT authentication classes — every request after login, not just
    the login moment itself."""

    def test_valid_token_rejected_off_allowlist(self, api_client, settings, superuser):
        """Token minted while unrestricted; the *next* request enforces the
        allowlist — proves this isn't only a login-time check."""
        response = api_client.post(
            reverse("auth:token-login"),
            {"username": superuser.username, "password": PASSWORD},
        )
        assert response.status_code == 200
        access = response.data["access"]

        settings.ALLOWED_SUPERUSER_IPS = ALLOWLIST
        api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        me_response = api_client.get(reverse("user-me"), REMOTE_ADDR=OFF_NETWORK)
        assert me_response.status_code == 401

    def test_valid_token_allowed_on_allowlist(self, api_client, settings, superuser):
        response = api_client.post(
            reverse("auth:token-login"),
            {"username": superuser.username, "password": PASSWORD},
        )
        access = response.data["access"]

        settings.ALLOWED_SUPERUSER_IPS = ALLOWLIST
        api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        me_response = api_client.get(reverse("user-me"), REMOTE_ADDR=ON_NETWORK)
        assert me_response.status_code == 200

    def test_non_superuser_token_unaffected_off_allowlist(self, api_client, settings, make_user):
        user = make_user(username="plainuser2", password=PASSWORD)
        response = api_client.post(
            reverse("auth:token-login"),
            {"username": user.username, "password": PASSWORD},
        )
        access = response.data["access"]

        settings.ALLOWED_SUPERUSER_IPS = ALLOWLIST
        api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        me_response = api_client.get(reverse("user-me"), REMOTE_ADDR=OFF_NETWORK)
        assert me_response.status_code == 200


@pytest.mark.django_db
class TestRefreshIPRestriction:
    def test_cookie_refresh_rejected_off_allowlist(self, api_client, settings, superuser):
        login_response = api_client.post(
            reverse("auth:cookie-login"),
            {"identifier": superuser.username, "password": PASSWORD},
        )
        assert login_response.status_code == 200

        settings.ALLOWED_SUPERUSER_IPS = ALLOWLIST
        refresh_response = api_client.post(reverse("auth:cookie-refresh"), REMOTE_ADDR=OFF_NETWORK)
        assert refresh_response.status_code == 401

    def test_cookie_refresh_allowed_on_allowlist(self, api_client, settings, superuser):
        login_response = api_client.post(
            reverse("auth:cookie-login"),
            {"identifier": superuser.username, "password": PASSWORD},
        )
        assert login_response.status_code == 200

        settings.ALLOWED_SUPERUSER_IPS = ALLOWLIST
        refresh_response = api_client.post(reverse("auth:cookie-refresh"), REMOTE_ADDR=ON_NETWORK)
        assert refresh_response.status_code == 200

    def test_token_refresh_rejected_off_allowlist(self, api_client, settings, superuser):
        login_response = api_client.post(
            reverse("auth:token-login"),
            {"username": superuser.username, "password": PASSWORD},
        )
        refresh_token = login_response.data["refresh"]

        settings.ALLOWED_SUPERUSER_IPS = ALLOWLIST
        refresh_response = api_client.post(
            reverse("auth:token-refresh"), {"refresh": refresh_token}, REMOTE_ADDR=OFF_NETWORK
        )
        assert refresh_response.status_code == 401

    def test_token_refresh_allowed_on_allowlist(self, api_client, settings, superuser):
        login_response = api_client.post(
            reverse("auth:token-login"),
            {"username": superuser.username, "password": PASSWORD},
        )
        refresh_token = login_response.data["refresh"]

        settings.ALLOWED_SUPERUSER_IPS = ALLOWLIST
        refresh_response = api_client.post(
            reverse("auth:token-refresh"), {"refresh": refresh_token}, REMOTE_ADDR=ON_NETWORK
        )
        assert refresh_response.status_code == 200

    def test_non_superuser_refresh_unaffected_off_allowlist(self, api_client, settings, make_user):
        user = make_user(username="plainuser3", password=PASSWORD)
        login_response = api_client.post(
            reverse("auth:token-login"),
            {"username": user.username, "password": PASSWORD},
        )
        refresh_token = login_response.data["refresh"]

        settings.ALLOWED_SUPERUSER_IPS = ALLOWLIST
        refresh_response = api_client.post(
            reverse("auth:token-refresh"), {"refresh": refresh_token}, REMOTE_ADDR=OFF_NETWORK
        )
        assert refresh_response.status_code == 200
