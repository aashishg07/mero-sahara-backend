"""Scoped role-assignment routes.

basename="user-role" keeps user-role-assign and user-role-remove. Two names
change to match the pattern: user-roles-in-scope -> user-role-in-scope (it was
the only plural one) and scope-users -> user-role-scope-users (it had dropped
the prefix entirely).

There is deliberately no list or retrieve here: a UserRole is reached through
its user, not enumerated on its own.
"""

from rest_framework.routers import SimpleRouter

from user.adapter.views.user_role_viewsets import UserRoleViewSet

router = SimpleRouter()
router.register(r"user-roles", UserRoleViewSet, basename="user-role")

urlpatterns = router.urls
