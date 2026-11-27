"""
POST /auth/register/ must read as a genuinely absent route when self-signup
is disabled — 404, byte-identical to hitting an unmapped URL — not a 403.
See local_docs/plan_v3.md Part 2.
"""

import pytest
from django.contrib.auth.models import User
from django.urls import reverse

REGISTER_PAYLOAD = {
    "username": "newsignup",
    "email": "newsignup@example.com",
    "password": "Signup@1234",
    "first_name": "New",
    "last_name": "Signup",
}


@pytest.mark.django_db
class TestSignupGating:
    def test_enabled_returns_201(self, api_client, site_info):
        assert site_info.allow_self_signup is True
        response = api_client.post(reverse("auth:register"), REGISTER_PAYLOAD)
        assert response.status_code == 201
        assert User.objects.filter(username="newsignup").exists()

    def test_disabled_returns_404(self, api_client, site_info):
        site_info.allow_self_signup = False
        site_info.save(update_fields=["allow_self_signup", "updated_at"])

        response = api_client.post(reverse("auth:register"), REGISTER_PAYLOAD)
        assert response.status_code == 404
        assert not User.objects.filter(username="newsignup").exists()

    def test_disabled_response_matches_standard_not_found_shape(self, api_client, site_info):
        """
        Pins the exact shape APIResponse.not_found() returns — the same
        helper every other "genuinely absent resource" 404 in this API uses
        (e.g. hard_delete's not-found branch) — so a client cannot
        distinguish this from any other 404 in the system. Not compared
        against an actually-unmapped URL: that never reaches DRF's
        exception handler at all (Django's URL resolver returns its own
        generic 404 before any view runs), so it isn't the right baseline.
        """
        site_info.allow_self_signup = False
        site_info.save(update_fields=["allow_self_signup", "updated_at"])

        response = api_client.post(reverse("auth:register"), REGISTER_PAYLOAD)
        assert response.status_code == 404
        assert response.data == {"message": "Resource not found"}

    def test_env_override_forces_off_even_when_db_flag_is_on(self, api_client, site_info, settings):
        """ALLOW_SELF_SIGNUP=False is a hard-off the DB flag cannot re-enable."""
        assert site_info.allow_self_signup is True
        settings.ALLOW_SELF_SIGNUP = False

        response = api_client.post(reverse("auth:register"), REGISTER_PAYLOAD)
        assert response.status_code == 404

    def test_env_unset_defers_to_db_flag(self, api_client, site_info, settings):
        settings.ALLOW_SELF_SIGNUP = None
        response = api_client.post(reverse("auth:register"), REGISTER_PAYLOAD)
        assert response.status_code == 201
