"""
Sanity suite for auth + user endpoints: login (both transports), token
refresh (both transports), forgot/reset/change password, logout, /me/, and
email verification.

Written pytest-native (rules/testing.md's fixture-based style) rather than
APITestCase, because the auth_mode parametrization (conftest.py) needs a
fixture, not a mixin.
"""

import datetime
import re

import pytest
from django.contrib.auth.models import User
from django.core import mail
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework_simplejwt.tokens import RefreshToken

from user.models import PasswordResetToken
from user.services.token_generator import account_activation_token
from user.tests.conftest import login_as

PASSWORD = "Auth@1234"


# ============================================================
# Login — token mode (Authorization header, stock SimpleJWT view)
# ============================================================


@pytest.mark.django_db
class TestTokenLogin:
    def test_success_returns_access_and_refresh(self, api_client, make_user):
        make_user(username="tokenuser", password=PASSWORD)
        response = api_client.post(
            reverse("auth:token-login"), {"username": "tokenuser", "password": PASSWORD}
        )
        assert response.status_code == 200
        assert "access" in response.data
        assert "refresh" in response.data

    def test_wrong_password_returns_401_generic(self, api_client, make_user):
        make_user(username="tokenuser2", password=PASSWORD)
        response = api_client.post(
            reverse("auth:token-login"), {"username": "tokenuser2", "password": "wrong"}
        )
        assert response.status_code == 401

    def test_unknown_identifier_returns_same_body_as_wrong_password(self, api_client, make_user):
        make_user(username="tokenuser3", password=PASSWORD)
        wrong_password_response = api_client.post(
            reverse("auth:token-login"), {"username": "tokenuser3", "password": "wrong"}
        )
        response = api_client.post(
            reverse("auth:token-login"), {"username": "does-not-exist", "password": PASSWORD}
        )
        assert response.status_code == 401
        # Enumeration check: identical message whether the account exists or not.
        assert response.data["message"] == wrong_password_response.data["message"]

    def test_inactive_user_returns_403_actionable_message(self, api_client, make_user):
        make_user(username="inactiveuser", password=PASSWORD, is_active=False)
        response = api_client.post(
            reverse("auth:token-login"), {"username": "inactiveuser", "password": PASSWORD}
        )
        # Deliberate exception to the no-enumeration rule (auth_serializers.py):
        # "Let this one through - user knows their account exists".
        assert response.status_code == 403

    def test_missing_password_returns_400(self, api_client, make_user):
        make_user(username="tokenuser4", password=PASSWORD)
        response = api_client.post(reverse("auth:token-login"), {"username": "tokenuser4"})
        assert response.status_code == 400

    def test_missing_username_returns_400(self, api_client):
        response = api_client.post(reverse("auth:token-login"), {"password": PASSWORD})
        assert response.status_code == 400


# ============================================================
# Login — cookie mode (httpOnly cookies)
# ============================================================


@pytest.mark.django_db
class TestCookieLogin:
    def test_success_sets_cookies(self, api_client, make_user, settings):
        make_user(username="cookielogin1", password=PASSWORD)
        response = api_client.post(
            reverse("auth:cookie-login"),
            {"identifier": "cookielogin1", "password": PASSWORD},
        )
        assert response.status_code == 200
        assert response.data["detail"] == "Logged in successfully"

        access_cookie = response.cookies[settings.ACCESS_TOKEN_COOKIE]
        refresh_cookie = response.cookies[settings.REFRESH_TOKEN_COOKIE]
        assert access_cookie.value
        assert refresh_cookie.value
        assert access_cookie["httponly"] == settings.COOKIE_HTTPONLY
        assert access_cookie["samesite"] == settings.COOKIE_SAMESITE

    def test_wrong_password_returns_401_no_cookies(self, api_client, make_user, settings):
        make_user(username="cookielogin2", password=PASSWORD)
        response = api_client.post(
            reverse("auth:cookie-login"),
            {"identifier": "cookielogin2", "password": "wrong"},
        )
        assert response.status_code == 401
        assert (
            settings.ACCESS_TOKEN_COOKIE not in response.cookies
            or not response.cookies[settings.ACCESS_TOKEN_COOKIE].value
        )

    def test_unknown_identifier_returns_401(self, api_client):
        response = api_client.post(
            reverse("auth:cookie-login"),
            {"identifier": "nobody-here", "password": PASSWORD},
        )
        assert response.status_code == 401

    def test_inactive_user_returns_403(self, api_client, make_user):
        make_user(username="cookieinactive", password=PASSWORD, is_active=False)
        response = api_client.post(
            reverse("auth:cookie-login"),
            {"identifier": "cookieinactive", "password": PASSWORD},
        )
        assert response.status_code == 403


# ============================================================
# Token refresh — token mode (stock TokenRefreshView)
# ============================================================


@pytest.mark.django_db
class TestTokenRefresh:
    def test_valid_refresh_returns_new_access(self, api_client, make_user):
        user = make_user(username="refreshuser1", password=PASSWORD)
        refresh = RefreshToken.for_user(user)
        response = api_client.post(reverse("auth:token-refresh"), {"refresh": str(refresh)})
        assert response.status_code == 200
        assert "access" in response.data

    def test_invalid_refresh_returns_401(self, api_client):
        response = api_client.post(reverse("auth:token-refresh"), {"refresh": "garbage-token"})
        assert response.status_code == 401

    def test_expired_refresh_returns_401(self, api_client, make_user):
        user = make_user(username="refreshuser2", password=PASSWORD)
        refresh = RefreshToken.for_user(user)
        refresh.set_exp(lifetime=datetime.timedelta(seconds=-1))
        response = api_client.post(reverse("auth:token-refresh"), {"refresh": str(refresh)})
        assert response.status_code == 401

    def test_refresh_still_works_after_logout(self, api_client, make_user):
        """
        GAP: no blacklist app is installed and ROTATE_REFRESH_TOKENS is False,
        so LogoutView only clears client-side cookies/session — it never
        revokes the JWT server-side. A refresh token captured before logout
        keeps working for its full 7-day lifetime. Pinning this explicitly
        rather than asserting the (currently false) ideal.
        """
        user = make_user(username="refreshuser3", password=PASSWORD)
        refresh = RefreshToken.for_user(user)
        api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}")
        logout_response = api_client.post(reverse("auth:logout"))
        assert logout_response.status_code == 200

        response = api_client.post(reverse("auth:token-refresh"), {"refresh": str(refresh)})
        assert response.status_code == 200  # still valid — see docstring


# ============================================================
# Token refresh — cookie mode
# ============================================================


@pytest.mark.django_db
class TestCookieRefresh:
    def test_valid_refresh_cookie_returns_new_cookie(self, api_client, make_user, settings):
        user = make_user(username="cookierefresh1", password=PASSWORD)
        refresh = RefreshToken.for_user(user)
        api_client.cookies[settings.REFRESH_TOKEN_COOKIE] = str(refresh)
        response = api_client.post(reverse("auth:cookie-refresh"))
        assert response.status_code == 200
        assert response.data["message"] == "Access token refreshed"
        assert response.cookies[settings.ACCESS_TOKEN_COOKIE].value

    def test_missing_refresh_cookie_returns_401(self, api_client):
        response = api_client.post(reverse("auth:cookie-refresh"))
        assert response.status_code == 401

    def test_invalid_refresh_cookie_returns_401(self, api_client, settings):
        api_client.cookies[settings.REFRESH_TOKEN_COOKIE] = "not-a-token"
        response = api_client.post(reverse("auth:cookie-refresh"))
        assert response.status_code == 401

    def test_expired_refresh_cookie_returns_401(self, api_client, make_user, settings):
        user = make_user(username="cookierefresh2", password=PASSWORD)
        refresh = RefreshToken.for_user(user)
        refresh.set_exp(lifetime=datetime.timedelta(seconds=-1))
        api_client.cookies[settings.REFRESH_TOKEN_COOKIE] = str(refresh)
        response = api_client.post(reverse("auth:cookie-refresh"))
        assert response.status_code == 401

    def test_reused_after_logout_still_works(self, api_client, make_user, settings):
        """Same stateless-JWT-logout gap as the token-mode refresh test."""
        user = make_user(username="cookierefresh3", password=PASSWORD)
        login_as(api_client, user, "cookie", PASSWORD)
        refresh_cookie_value = api_client.cookies[settings.REFRESH_TOKEN_COOKIE].value

        logout_response = api_client.post(reverse("auth:logout"))
        assert logout_response.status_code == 200

        api_client.cookies[settings.REFRESH_TOKEN_COOKIE] = refresh_cookie_value
        response = api_client.post(reverse("auth:cookie-refresh"))
        assert response.status_code == 200  # still valid — see docstring above


# ============================================================
# Forgot password
# ============================================================


@pytest.mark.django_db
class TestForgotPassword:
    def test_known_email_returns_200_generic_message(self, api_client, make_user):
        make_user(username="forgot1", email="forgot1@example.com", password=PASSWORD)
        response = api_client.post(
            reverse("auth:forgot-password"), {"email": "forgot1@example.com"}
        )
        assert response.status_code == 200

    def test_unknown_email_returns_identical_200(self, api_client, make_user):
        make_user(username="forgot2", email="forgot2@example.com", password=PASSWORD)
        known_response = api_client.post(
            reverse("auth:forgot-password"), {"email": "forgot2@example.com"}
        )
        unknown_response = api_client.post(
            reverse("auth:forgot-password"), {"email": "nobody@example.com"}
        )
        assert unknown_response.status_code == known_response.status_code == 200
        assert unknown_response.data == known_response.data

    def test_only_known_email_creates_a_token_row(self, api_client, make_user):
        user = make_user(username="forgot3", email="forgot3@example.com", password=PASSWORD)
        api_client.post(reverse("auth:forgot-password"), {"email": "nobody2@example.com"})
        assert PasswordResetToken.objects.count() == 0

        api_client.post(reverse("auth:forgot-password"), {"email": "forgot3@example.com"})
        assert PasswordResetToken.objects.filter(user=user).count() == 1

    def test_missing_email_field_returns_200_no_crash(self, api_client):
        response = api_client.post(reverse("auth:forgot-password"), {})
        assert response.status_code == 200


# ============================================================
# Reset password
# ============================================================


def _request_reset_token(api_client, user, email):
    api_client.post(reverse("auth:forgot-password"), {"email": email})
    token_row = PasswordResetToken.objects.get(user=user)
    uid = urlsafe_base64_encode(force_bytes(user.id))
    return uid, token_row.token


@pytest.mark.django_db
class TestResetPassword:
    def test_valid_token_resets_password_and_allows_login(self, api_client, make_user):
        user = make_user(username="reset1", email="reset1@example.com", password=PASSWORD)
        uid, token = _request_reset_token(api_client, user, "reset1@example.com")

        response = api_client.post(
            reverse("auth:reset-password", kwargs={"uidb64": uid, "token": token}),
            {"new_password": "NewPass@123", "confirm_password": "NewPass@123"},
        )
        assert response.status_code == 200

        login = api_client.post(
            reverse("auth:token-login"), {"username": "reset1", "password": "NewPass@123"}
        )
        assert login.status_code == 200

    def test_mismatched_passwords_returns_400(self, api_client, make_user):
        user = make_user(username="reset2", email="reset2@example.com", password=PASSWORD)
        uid, token = _request_reset_token(api_client, user, "reset2@example.com")

        response = api_client.post(
            reverse("auth:reset-password", kwargs={"uidb64": uid, "token": token}),
            {"new_password": "NewPass@123", "confirm_password": "Different@123"},
        )
        assert response.status_code == 400

    def test_weak_password_returns_400(self, api_client, make_user):
        user = make_user(username="reset3", email="reset3@example.com", password=PASSWORD)
        uid, token = _request_reset_token(api_client, user, "reset3@example.com")

        response = api_client.post(
            reverse("auth:reset-password", kwargs={"uidb64": uid, "token": token}),
            {"new_password": "short", "confirm_password": "short"},
        )
        assert response.status_code == 400

    def test_malformed_uid_returns_400(self, api_client):
        response = api_client.post(
            reverse("auth:reset-password", kwargs={"uidb64": "not-base64!!", "token": "whatever"}),
            {"new_password": "NewPass@123", "confirm_password": "NewPass@123"},
        )
        assert response.status_code == 400

    def test_wrong_token_returns_400(self, api_client, make_user):
        user = make_user(username="reset4", email="reset4@example.com", password=PASSWORD)
        uid, _real_token = _request_reset_token(api_client, user, "reset4@example.com")

        response = api_client.post(
            reverse("auth:reset-password", kwargs={"uidb64": uid, "token": "wrong-token"}),
            {"new_password": "NewPass@123", "confirm_password": "NewPass@123"},
        )
        assert response.status_code == 400

    def test_expired_token_returns_400(self, api_client, make_user, settings):
        user = make_user(username="reset5", email="reset5@example.com", password=PASSWORD)
        uid, token = _request_reset_token(api_client, user, "reset5@example.com")

        expiry_minutes = int(settings.PASSWORD_RESET_EXPIRY_MINUTES)
        PasswordResetToken.objects.filter(user=user, token=token).update(
            created_at=timezone.now() - datetime.timedelta(minutes=expiry_minutes + 1)
        )

        response = api_client.post(
            reverse("auth:reset-password", kwargs={"uidb64": uid, "token": token}),
            {"new_password": "NewPass@123", "confirm_password": "NewPass@123"},
        )
        assert response.status_code == 400

    def test_token_is_single_use(self, api_client, make_user):
        user = make_user(username="reset6", email="reset6@example.com", password=PASSWORD)
        uid, token = _request_reset_token(api_client, user, "reset6@example.com")
        url = reverse("auth:reset-password", kwargs={"uidb64": uid, "token": token})
        payload = {"new_password": "NewPass@123", "confirm_password": "NewPass@123"}

        first = api_client.post(url, payload)
        assert first.status_code == 200

        second = api_client.post(url, payload)
        assert second.status_code == 400  # token row was deleted after first success


# ============================================================
# Change password — parametrized on auth_mode
# ============================================================


@pytest.mark.django_db
class TestChangePassword:
    def test_correct_old_password_succeeds_and_allows_relogin(
        self, api_client, make_user, auth_mode
    ):
        user = make_user(username=f"change_{auth_mode}", password=PASSWORD)
        login_as(api_client, user, auth_mode, PASSWORD)

        response = api_client.post(
            reverse("auth:change-password"),
            {
                "old_password": PASSWORD,
                "new_password": "Changed@123",
                "confirm_password": "Changed@123",
            },
        )
        assert response.status_code == 200

        relogin = api_client.post(
            reverse("auth:token-login"),
            {"username": user.username, "password": "Changed@123"},
        )
        assert relogin.status_code == 200

    def test_wrong_old_password_returns_400(self, api_client, make_user, auth_mode):
        user = make_user(username=f"changewrong_{auth_mode}", password=PASSWORD)
        login_as(api_client, user, auth_mode, PASSWORD)

        response = api_client.post(
            reverse("auth:change-password"),
            {
                "old_password": "totally-wrong",
                "new_password": "Changed@123",
                "confirm_password": "Changed@123",
            },
        )
        assert response.status_code == 400

    def test_mismatched_new_password_returns_400(self, api_client, make_user, auth_mode):
        user = make_user(username=f"changemismatch_{auth_mode}", password=PASSWORD)
        login_as(api_client, user, auth_mode, PASSWORD)

        response = api_client.post(
            reverse("auth:change-password"),
            {
                "old_password": PASSWORD,
                "new_password": "Changed@123",
                "confirm_password": "Different@123",
            },
        )
        assert response.status_code == 400

    def test_unauthenticated_returns_401(self, api_client, auth_mode):
        response = api_client.post(
            reverse("auth:change-password"),
            {
                "old_password": PASSWORD,
                "new_password": "Changed@123",
                "confirm_password": "Changed@123",
            },
        )
        assert response.status_code == 401


# ============================================================
# Logout — parametrized on auth_mode
# ============================================================


@pytest.mark.django_db
class TestLogout:
    def test_authenticated_logout_clears_cookies(self, api_client, make_user, auth_mode, settings):
        user = make_user(username=f"logout_{auth_mode}", password=PASSWORD)
        login_as(api_client, user, auth_mode, PASSWORD)

        response = api_client.post(reverse("auth:logout"))
        assert response.status_code == 200
        for cookie_name in (
            "sessionid",
            settings.ACCESS_TOKEN_COOKIE,
            settings.REFRESH_TOKEN_COOKIE,
        ):
            assert str(response.cookies[cookie_name]["max-age"]) == "0"

    def test_unauthenticated_returns_401(self, api_client, auth_mode):
        response = api_client.post(reverse("auth:logout"))
        assert response.status_code == 401

    def test_pre_logout_access_token_still_valid_after(self, api_client, make_user, auth_mode):
        """
        GAP: same stateless-JWT-logout limitation as the refresh tests — a
        previously issued access token (whether carried via header or cookie)
        keeps authenticating after logout, up to its natural 15-minute expiry,
        because LogoutView only clears the client-side cookie/session, it
        never revokes the token. This test pins that current behavior.
        """
        user = make_user(username=f"logoutreplay_{auth_mode}", password=PASSWORD)
        login_as(api_client, user, auth_mode, PASSWORD)

        if auth_mode == "cookie":
            from django.conf import settings as dj_settings

            pre_logout_access_token = api_client.cookies[dj_settings.ACCESS_TOKEN_COOKIE].value

        logout_response = api_client.post(reverse("auth:logout"))
        assert logout_response.status_code == 200

        if auth_mode == "cookie":
            # logout's Set-Cookie already expired the client's copy — restore
            # the pre-logout value to replay it and prove the token itself,
            # not just the cookie, is untouched server-side.
            api_client.cookies[dj_settings.ACCESS_TOKEN_COOKIE] = pre_logout_access_token

        me_response = api_client.get(reverse("user-me"))
        assert me_response.status_code == 200  # still authenticated — see docstring


# ============================================================
# /user/me/ smoke test — parametrized on auth_mode
# ============================================================


@pytest.mark.django_db
class TestMeSmoke:
    def test_authenticated_returns_user_data(self, api_client, make_user, auth_mode):
        user = make_user(username=f"me_{auth_mode}", password=PASSWORD)
        login_as(api_client, user, auth_mode, PASSWORD)

        response = api_client.get(reverse("user-me"))
        assert response.status_code == 200
        assert response.data["username"] == user.username

    def test_unauthenticated_returns_401(self, api_client, auth_mode):
        response = api_client.get(reverse("user-me"))
        assert response.status_code == 401

    def test_cross_mode_transport_is_rejected(self, api_client, make_user, auth_mode):
        """
        Proves the auth_mode fixture is actually switching behavior: the
        transport NOT selected by auth_mode must fail even with valid
        credentials attached via the other transport.
        """
        user = make_user(username=f"cross_{auth_mode}", password=PASSWORD)
        other_mode = "cookie" if auth_mode == "jwt" else "jwt"
        login_as(api_client, user, other_mode, PASSWORD)

        response = api_client.get(reverse("user-me"))
        assert response.status_code == 401


# ============================================================
# Authenticator ordering (both transports registered together)
# ============================================================


@pytest.mark.django_db
class TestAuthenticatorOrdering:
    """
    Both authenticators are registered at once (config/settings.py), header
    first. These tests use the real DEFAULT_AUTHENTICATION_CLASSES — no
    auth_mode fixture — because the ordering itself is what's under test.
    """

    def test_valid_header_wins_over_a_garbage_cookie(self, api_client, make_user, settings):
        """
        Regression: CookieJWTAuthentication raises AuthenticationFailed on a
        bad cookie rather than returning None, and DRF's _authenticate
        re-raises any APIException instead of trying the next authenticator.
        With the cookie class listed first, a stale/foreign access_token
        cookie would abort the chain and 401 the request even when it carried
        a valid Authorization header. Header-first prevents that.
        """
        user = make_user(username="orderheader", password=PASSWORD)
        login_data = login_as(api_client, user, "jwt", PASSWORD)

        api_client.cookies[settings.ACCESS_TOKEN_COOKIE] = "not-a-real-jwt"

        response = api_client.get(reverse("user-me"))
        assert response.status_code == 200, (
            "a valid Bearer header must authenticate even with a garbage cookie present"
        )
        assert response.data["username"] == user.username
        assert login_data  # sanity: the header login actually returned tokens

    def test_cookie_still_works_when_no_header_present(self, api_client, make_user):
        """The header-first ordering must not break plain cookie auth."""
        user = make_user(username="ordercookie", password=PASSWORD)
        login_as(api_client, user, "cookie", PASSWORD)

        response = api_client.get(reverse("user-me"))
        assert response.status_code == 200
        assert response.data["username"] == user.username

    def test_garbage_cookie_alone_still_rejected(self, api_client, settings):
        """A bad cookie with no header is still a 401 — nothing is newly trusted."""
        api_client.cookies[settings.ACCESS_TOKEN_COOKIE] = "not-a-real-jwt"

        response = api_client.get(reverse("user-me"))
        assert response.status_code == 401


# ============================================================
# Email verification
# ============================================================


def _activation_url(user):
    """Build the real activation URL the emailed link would contain."""
    return reverse(
        "auth:email-verification",
        kwargs={
            "uidb64": urlsafe_base64_encode(force_bytes(user.id)),
            "token": account_activation_token.make_token(user),
        },
    )


@pytest.mark.django_db
class TestEmailVerification:
    def test_valid_link_activates_user(self, api_client, make_user):
        user = make_user(username="verify1", password=PASSWORD, is_active=False)

        response = api_client.get(_activation_url(user))
        assert response.status_code == 302

        user.refresh_from_db()
        assert user.is_active is True

    def test_malformed_uid_returns_invalid_message(self, api_client):
        response = api_client.get(
            reverse(
                "auth:email-verification", kwargs={"uidb64": "not-base64!!", "token": "any-string"}
            )
        )
        assert response.status_code == 200
        assert b"invalid" in response.content.lower()

    def test_forged_token_is_rejected(self, api_client, make_user):
        """
        Regression for a real vulnerability: activate_user() used to decode
        `uid`, confirm the user existed, and activate unconditionally — the
        `token` segment was accepted but never validated. Since uids are just
        base64'd sequential integers, anyone could iterate them and silently
        re-activate accounts an admin had deliberately deactivated, defeating
        the UserInactiveException login gate.
        """
        user = make_user(username="verify2", password=PASSWORD, is_active=False)
        uid = urlsafe_base64_encode(force_bytes(user.id))

        response = api_client.get(
            reverse(
                "auth:email-verification",
                kwargs={"uidb64": uid, "token": "totally-made-up-token"},
            )
        )
        assert response.status_code == 200
        assert b"invalid" in response.content.lower()

        user.refresh_from_db()
        assert user.is_active is False

    def test_another_users_valid_token_is_rejected(self, api_client, make_user):
        """A token is bound to one user — it must not activate a different one."""
        victim = make_user(username="verify_victim", password=PASSWORD, is_active=False)
        attacker = make_user(username="verify_attacker", password=PASSWORD, is_active=False)

        response = api_client.get(
            reverse(
                "auth:email-verification",
                kwargs={
                    "uidb64": urlsafe_base64_encode(force_bytes(victim.id)),
                    "token": account_activation_token.make_token(attacker),
                },
            )
        )
        assert response.status_code == 200
        victim.refresh_from_db()
        assert victim.is_active is False

    def test_activation_link_is_single_use(self, api_client, make_user):
        """
        The generator hashes user.is_active, so activating changes the hash
        and the same link stops validating — replay protection for free.
        """
        user = make_user(username="verify3", password=PASSWORD, is_active=False)
        url = _activation_url(user)

        assert api_client.get(url).status_code == 302
        user.refresh_from_db()
        assert user.is_active is True

        replay = api_client.get(url)
        assert replay.status_code == 200
        assert b"invalid" in replay.content.lower()


# ============================================================
# Registration → activation gate (end to end)
# ============================================================

REGISTRATION_PAYLOAD = {
    "username": "newsignup",
    "email": "newsignup@example.com",
    "password": "NewSignup@123",
    "first_name": "New",
    "last_name": "Signup",
}


@pytest.mark.django_db
class TestRegistrationRequiresActivation:
    def test_registration_creates_an_inactive_user(self, api_client):
        response = api_client.post(reverse("auth:register"), REGISTRATION_PAYLOAD)
        assert response.status_code == 201

        user = User.objects.get(username="newsignup")
        assert user.is_active is False, "a freshly registered user must not be usable yet"

    def test_unactivated_user_cannot_log_in(self, api_client):
        api_client.post(reverse("auth:register"), REGISTRATION_PAYLOAD)

        response = api_client.post(
            reverse("auth:token-login"),
            {"username": "newsignup", "password": REGISTRATION_PAYLOAD["password"]},
        )
        # UserInactiveException — deliberately actionable rather than a
        # generic 401, see auth_serializers.py.
        assert response.status_code == 403

    def test_emailed_link_activates_and_unblocks_login(self, api_client, settings):
        """
        The whole point of the gate: the link that actually lands in the
        user's inbox must work. Previously the email carried only a bare
        LOGIN_URL with no uid and no token, so this flow was impossible.
        """
        settings.SEND_EMAILS = True  # overrides the autouse _no_emails fixture
        settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
        settings.CELERY_TASK_ALWAYS_EAGER = True

        api_client.post(reverse("auth:register"), REGISTRATION_PAYLOAD)

        assert len(mail.outbox) == 1, "registration must send exactly one activation email"
        html_body = mail.outbox[0].alternatives[0][0]

        match = re.search(r"/api/v1/auth/email-verification/[^/]+/[^/\"'\s]+/", html_body)
        assert match, f"no activation link found in the email body: {html_body[:400]}"
        activation_path = match.group(0)

        assert api_client.get(activation_path).status_code == 302

        user = User.objects.get(username="newsignup")
        assert user.is_active is True

        login = api_client.post(
            reverse("auth:token-login"),
            {"username": "newsignup", "password": REGISTRATION_PAYLOAD["password"]},
        )
        assert login.status_code == 200
        assert "access" in login.data
