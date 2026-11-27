"""Permission routes.

basename="permission" keeps permission-list and permission-detail. Retired:
permission-create -> permission-list (POST), permission-update /
permission-delete -> permission-detail (PUT / DELETE).

Create, update and delete remain superuser-only — every codename is hardcoded
into a @require_permission call in source, so minting one at runtime gates
nothing. See .claude/rules/rbac.md.
"""

from rest_framework.routers import SimpleRouter

from user.adapter.views.permission_viewsets import PermissionViewSet

router = SimpleRouter()
router.register(r"permissions", PermissionViewSet, basename="permission")

urlpatterns = router.urls
