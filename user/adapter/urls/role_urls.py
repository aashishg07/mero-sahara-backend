"""Role routes.

basename="role" so the router regenerates the names this module already
published: role-list, role-detail, role-assign-permissions, role-assign-user,
role-remove-user. Three names retired because the router folds them into the
collection/detail routes by method: add-role -> role-list (POST),
role-update / role-delete -> role-detail (PATCH / DELETE).
"""

from rest_framework.routers import SimpleRouter

from user.adapter.views.role_viewsets import RoleViewSet

router = SimpleRouter()
router.register(r"roles", RoleViewSet, basename="role")

urlpatterns = router.urls
