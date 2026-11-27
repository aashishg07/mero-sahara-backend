import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient
from rest_framework.views import APIView

from user.adapter.authentication.jwt_authentication import (
    CookieJWTAuthentication,
    CustomJWTAuthentication,
)
from user.models import UserProfile

AUTH_CLASS_BY_MODE = {
    "jwt": CustomJWTAuthentication,
    "cookie": CookieJWTAuthentication,
}


@pytest.fixture(autouse=True)
def _no_emails(settings):
    """Never hit Celery/SMTP from a test — matches SEND_EMAILS=False in CI."""
    settings.SEND_EMAILS = False


@pytest.fixture(autouse=True)
def _no_superuser_ip_restriction(settings):
    """
    Force ALLOWED_SUPERUSER_IPS empty for every test in this module by
    default. Without this, a developer with the var set in their local .env
    gets confusing, environment-dependent failures in every login/refresh/
    hard-delete test that authenticates a superuser. Tests that specifically
    exercise the restriction (see common/tests/test_superuser_ip.py) set it
    explicitly per test.
    """
    settings.ALLOWED_SUPERUSER_IPS = []


@pytest.fixture(autouse=True)
def _no_auth_throttle(monkeypatch):
    """
    AuthAnonRateThrottle (scope 'auth_anon', default 5/min) keys on client IP
    — every APIClient request in this test run shares one IP, so its cache
    bucket accumulates across the whole session, not per-test. Left alone,
    later tests 429 regardless of what they're actually checking. Throttling
    itself isn't under test here, so raise the rate out of the way.
    """
    from user.adapter.views.auth_viewsets import AuthAnonRateThrottle

    monkeypatch.setattr(AuthAnonRateThrottle, "THROTTLE_RATES", {"auth_anon": "100000/min"})


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def make_user(db):
    """
    Create a Django User + UserProfile.

    Profile creation is explicit (no post_save signal, per
    rules/architecture.md), so raw User.objects.create_user() must be paired
    with an explicit UserProfile.objects.create() — same pattern already used
    in test_user_apis.py.
    """

    def _make_user(
        username="authuser", email="auth@example.com", password="Auth@1234", is_active=True
    ):
        user = User.objects.create_user(
            username=username, email=email, password=password, is_active=is_active
        )
        UserProfile.objects.create(user=user, username=user.username, email=user.email)
        return user

    return _make_user


@pytest.fixture(params=["jwt", "cookie"])
def auth_mode(request, monkeypatch):
    """
    Force which authenticator protects every view, for this test only.

    `AUTH` env var picks DEFAULT_AUTHENTICATION_CLASSES once, at Django
    startup (config/settings.py:111-123) — that list is then baked onto
    `rest_framework.views.APIView.authentication_classes` as a plain class
    attribute the moment DRF's views module is first imported. Overriding
    `settings.REST_FRAMEWORK` afterwards does NOT change it: DRF's
    `setting_changed` handler only clears `api_settings`'s internal cache, it
    does not touch the concrete list already assigned on APIView. None of the
    views in `user/`/`config/` set `authentication_classes` themselves (see
    the module-level grep result while designing this fixture), so every one
    of them resolves it via inheritance from APIView — patching the base
    class attribute here is therefore the only thing that actually changes
    which authenticator a request goes through, without restarting the
    process for each AUTH value.
    """
    monkeypatch.setattr(APIView, "authentication_classes", [AUTH_CLASS_BY_MODE[request.param]])
    return request.param


def login_as(client, user, mode, password):
    """
    Log in through the real endpoint for `mode` — never force_authenticate,
    which would bypass the authenticator under test.
    """
    if mode == "jwt":
        from django.urls import reverse

        response = client.post(
            reverse("auth:token-login"), {"username": user.username, "password": password}
        )
        assert response.status_code == 200, response.data
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        return response.data
    else:
        from django.urls import reverse

        response = client.post(
            reverse("auth:cookie-login"),
            {"identifier": user.username, "password": password},
        )
        assert response.status_code == 200, response.data
        return response.data
