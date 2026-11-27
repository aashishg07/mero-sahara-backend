"""
Client IP resolution and the superuser IP allowlist check.

Used at every superuser-authentication enforcement point: the JWT
authentication classes, both login endpoints, both refresh endpoints, and the
Django-admin middleware. See rules/rbac.md and local_docs/plan_v3.md (Part 3).
"""

import ipaddress

from django.conf import settings


def get_client_ip(request) -> str:
    """
    Real client IP, respecting the existing trusted-proxy setup
    (USE_TRUSTED_PROXY / SECURE_PROXY_SSL_HEADER in config/settings.py).

    SECURITY: X-Forwarded-For is only trusted when USE_TRUSTED_PROXY=True,
    which asserts nginx *overwrites* (not appends to) that header with the
    real connecting IP (proxy_set_header X-Forwarded-For $remote_addr;). If a
    deployment's nginx ever blindly forwards a client-supplied header
    instead, an attacker can spoof an allowlisted IP and defeat this check
    entirely — that is an nginx-config contract this function cannot verify.
    """
    if getattr(settings, "USE_TRUSTED_PROXY", False):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")


def is_ip_allowlisted(ip: str) -> bool:
    """
    True when ip is within ALLOWED_SUPERUSER_IPS, or when that setting is
    empty/unset (no-op default — safe for local dev and every existing fork
    that hasn't adopted this restriction).
    """
    allowed = settings.ALLOWED_SUPERUSER_IPS
    if not allowed:
        return True
    try:
        client = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(client in net for net in allowed)
