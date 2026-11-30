"""Request-scoped context (actor IP) for audit logging.

A ContextVar rather than threading.local so it is also correct under ASGI.
"""

from contextvars import ContextVar

_client_ip: ContextVar[str | None] = ContextVar("audit_client_ip", default=None)


def set_client_ip(ip):
    return _client_ip.set(ip)


def reset_client_ip(token):
    _client_ip.reset(token)


def get_client_ip_ctx():
    return _client_ip.get()
