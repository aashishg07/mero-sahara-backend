"""
Restricts Django's built-in /admin/ to allowlisted IPs, production only.

Django admin uses session auth and never touches the JWT authentication
classes (see user/adapter/authentication/jwt_authentication.py), so it needs
its own enforcement point — this is that point. Scoped to
PROJECT_ENVIRONMENT == "production" so a developer is never locked out of
/admin/ on a local machine or a shared staging box by an allowlist meant for
production traffic.
"""

from django.conf import settings
from django.http import HttpResponseNotFound

from common.utils.client_ip import get_client_ip, is_ip_allowlisted


class AdminIPRestrictionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            settings.PROJECT_ENVIRONMENT == "production"
            and request.path.startswith(settings.ADMIN_URL_PREFIX)
            and not is_ip_allowlisted(get_client_ip(request))
        ):
            # 404, not 403: hides the admin's existence from scanners off the
            # allowlist, matching the "reads as absent" convention used for
            # signup gating elsewhere in this change.
            return HttpResponseNotFound()
        return self.get_response(request)
