from common.utils.client_ip import get_client_ip

from .context import reset_client_ip, set_client_ip


class AuditContextMiddleware:
    """Stores the caller's IP so audit.record() can stamp it without a request."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = set_client_ip(get_client_ip(request))
        try:
            return self.get_response(request)
        finally:
            reset_client_ip(token)
