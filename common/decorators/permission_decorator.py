"""
Permission Decorator
Framework-agnostic decorators for permission checking
"""

from collections.abc import Callable
from functools import wraps


def require_permission(
    permission_code: str, scope: str | None = None, scope_from_url: str | None = None
):
    """
    The permission decorator. One decorator for every endpoint.

    Always checks `permission_code` via has_perm() (superuser bypasses it
    entirely). Passing `scope`/`scope_from_url` adds a second, narrower check:
    does the caller's UserRole assignment cover the *specific* resource named
    in the URL — e.g. `scope="project", scope_from_url="pk"` on a detail
    endpoint whose URL is `.../projects/<pk>/...`.

    Both must be given together. `scope` is a key of settings.RBAC_SCOPE_MODELS
    (which model the resource is); `scope_from_url` is the URL kwarg holding
    its id. Omit both for an endpoint that has no single resource to check —
    it is then permission-only, exactly as this boilerplate always behaved
    before scoping existed. See user/services/scope_access.py and rules/rbac.md.

    Usage:
        @action(detail=False, methods=["post"])
        @require_permission('user_can_create')
        def create_user(self, request):
            pass

        @action(detail=True, methods=["get"])
        @require_permission('project_can_view', scope="project", scope_from_url="pk")
        def project_detail(self, request, pk=None):
            pass
    """

    # Fail at import time, not per request. Passing `scope` without
    # `scope_from_url` made kwargs.get(None) return None, which denied every
    # non-superuser with an ordinary 403 — a whole endpoint silently closed, and
    # nothing in the response to say why. The docstring said "both must be given
    # together"; now the code enforces it.
    if (scope is None) != (scope_from_url is None):
        from django.core.exceptions import ImproperlyConfigured

        raise ImproperlyConfigured(
            f"require_permission({permission_code!r}): pass scope and "
            f"scope_from_url together, or neither. Got scope={scope!r}, "
            f"scope_from_url={scope_from_url!r}."
        )

    def decorator(func: Callable):
        @wraps(func)
        def wrapper(*args, **kwargs):
            user = _extract_user(args, kwargs)

            if not user or not user.is_authenticated:
                return _authentication_required_response()

            from user.wiring import get_permission_check_usecase

            usecase = get_permission_check_usecase()

            if not usecase.user_has_permission(user.id, permission_code):
                return _permission_denied_response()

            if scope is not None:
                # Superuser bypass has to happen here too, separately from
                # has_perm() above: a superuser may hold no UserRole at all,
                # and can_access(None, ...) always denies.
                if not user.is_superuser:
                    resource_id = kwargs.get(scope_from_url)
                    if resource_id is None or not _resource_in_scope(user.id, scope, resource_id):
                        return _permission_denied_response()

            return func(*args, **kwargs)

        return wrapper

    return decorator


def _resource_in_scope(user_id: int, scope: str, resource_id) -> bool:
    """
    Resolve the caller's UserRole and check it against `resource_id`.

    Imported lazily to keep this module importable before django.setup()
    (models can't be resolved until the app registry is ready) — same reason
    the permission usecase factory above is imported inside the wrapper.
    """
    from user.models import UserRole
    from user.services.scope_access import can_access, scope_model

    model = scope_model(scope)
    if model is None:
        return False

    role = UserRole.objects.filter(user_id=user_id).first()
    return can_access(role, model, resource_id)


def require_superuser(func: Callable):
    """
    Restrict an endpoint to superusers — the developer tier, not a product role.

    For endpoints whose effect is meaningless or dangerous to expose as a
    grantable permission. The permission CRUD endpoints are the case this was
    built for: every codename is hardcoded into a @require_permission(...) call
    in source, so creating one at runtime yields a row nothing checks, and
    renaming or deleting one silently breaks whatever gate used it.

    Deliberately a decorator returning APIResponse.forbidden(...) rather than a
    DRF BasePermission: BasePermission raises DRF's own PermissionDenied, whose
    body is shaped differently from every other 403 this API returns (see
    common/exceptions/exception_handler.py). Same reasoning, and same shape, as
    require_permission above — see rules/rbac.md.

    Usage:
        @action(detail=False, methods=["post"])
        @require_superuser
        def create_permission(self, request):
            pass
    """

    @wraps(func)
    def wrapper(*args, **kwargs):
        user = _extract_user(args, kwargs)

        if not user or not user.is_authenticated:
            return _authentication_required_response()

        if not user.is_superuser:
            return _permission_denied_response()

        return func(*args, **kwargs)

    return wrapper


# require_permission_in_scope used to live here: a second decorator that
# inferred a scope_type from the *name* of a URL kwarg ("project_id" ->
# "project"). It is gone. It had zero call sites, and the split it created —
# two decorators, two usecase methods, two repository paths — is what made
# scoped RBAC unreachable in practice. `scope=`/`scope_from_url=` on
# require_permission above is the one mechanism now; there is no header to
# extract — the URL kwarg named by scope_from_url already carries the id.


def _extract_user(args, kwargs):
    """
    Extract user from function arguments.
    Supports Django REST Framework pattern: (self, request)
    """
    # Django DRF pattern: first arg is 'self', second is 'request'
    if len(args) >= 2 and hasattr(args[1], "user"):
        return args[1].user

    # Try to find request in kwargs
    if "request" in kwargs and hasattr(kwargs["request"], "user"):
        return kwargs["request"].user

    # FastAPI pattern (future support): look for 'current_user' in kwargs
    if "current_user" in kwargs:
        return kwargs["current_user"]

    if "user" in kwargs:
        return kwargs["user"]

    # ImproperlyConfigured, not ValueError: this is a wiring mistake, and
    # custom_exception_handler does not match ValueError — it would surface as a
    # bare 500. See .claude/rules/exceptions.md.
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured(
        "require_permission could not find a request/user in the decorated "
        "function's arguments. It expects the DRF (self, request) signature."
    )


def _authentication_required_response():
    """Return authentication required response for Django REST Framework"""
    from common.utils import APIResponse

    return APIResponse.unauthorized("Authentication required")


def _permission_denied_response():
    """Return permission denied response for Django REST Framework"""
    from common.utils import APIResponse

    return APIResponse.forbidden("Insufficient permissions")
