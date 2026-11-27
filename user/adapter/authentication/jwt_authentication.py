import logging

from django.conf import settings
from rest_framework import exceptions
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError

from common.utils.client_ip import get_client_ip, is_ip_allowlisted
from user.domain.error.errors import UserInactiveException

logger = logging.getLogger(__name__)


class CustomJWTAuthentication(JWTAuthentication):
    """Header-based JWT auth that additionally rejects deactivated users."""

    def get_user(self, validated_token):
        """Resolve the token's user, refusing inactive accounts."""
        user = super().get_user(validated_token)

        if not user.is_active:
            raise UserInactiveException()

        return user

    def _enforce_superuser_ip(self, request, user):
        """
        Reject a superuser authenticating from off the ALLOWED_SUPERUSER_IPS
        allowlist. No-op for non-superusers and when the allowlist is unset.

        Shared by both authenticate() below and CookieJWTAuthentication's
        override (which does not call super().authenticate(), so it cannot
        inherit this check through the normal MRO — it calls this helper
        directly instead). Generic message per security.md's no-enumeration
        rule; the rejection itself is logged server-side so an operator can
        actually debug a lockout.
        """
        if user.is_superuser and not is_ip_allowlisted(get_client_ip(request)):
            logger.warning(
                "Superuser authentication rejected from disallowed IP",
                extra={"user_id": user.id, "ip": get_client_ip(request)},
            )
            raise exceptions.AuthenticationFailed("Invalid token")
        return user

    def authenticate(self, request):
        """Authenticate via the Authorization header, then apply the
        superuser IP restriction on top of the normal JWT result."""
        result = super().authenticate(request)
        if result is None:
            return None
        user, validated_token = result
        self._enforce_superuser_ip(request, user)
        return user, validated_token


class CookieJWTAuthentication(CustomJWTAuthentication):
    """
    Reads the JWT from a cookie instead of the Authorization header.

    Extends CustomJWTAuthentication — NOT JWTAuthentication — so cookie auth
    enforces the same is_active check as header auth. Previously these were
    siblings, which meant a deactivated user was rejected in header mode but
    reported only "Invalid token" in cookie mode.
    """

    def authenticate(self, request):
        """Authenticate from the access-token cookie, or return None if absent."""
        token = request.COOKIES.get(settings.ACCESS_TOKEN_COOKIE)
        if not token:
            # No cookie: not an auth failure, just not this authenticator.
            return None

        # Only token problems are converted to a generic 401. UserInactiveException
        # from get_user() is deliberately allowed to propagate so the exception
        # handler renders its own message instead of being flattened.
        try:
            validated_token = self.get_validated_token(token)
        except (InvalidToken, TokenError) as exc:
            # Log the cause — the previous bare `except Exception as e` bound the
            # error and discarded it, so expired/malformed/revoked were
            # indistinguishable in production.
            logger.info("Cookie JWT rejected: %s", exc.__class__.__name__)
            raise exceptions.AuthenticationFailed("Invalid token") from exc

        user = self.get_user(validated_token)
        # This method fully overrides JWTAuthentication.authenticate() rather
        # than calling super(), so it does not go through
        # CustomJWTAuthentication.authenticate()'s IP check above — call the
        # shared helper directly instead.
        self._enforce_superuser_ip(request, user)
        return (user, validated_token)
