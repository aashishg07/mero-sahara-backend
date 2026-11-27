"""User routes.

basename="user" regenerates most of the names this module published: user-list,
user-me, user-invite, user-deactivate, user-activate, user-restore,
user-deleted-list, user-hard-delete.

Renamed, because the router folds them into the detail route by method:
  user-retrieve, user-soft-delete, user-edit-by-id -> user-detail
  user-edit                                        -> user-me (PATCH/PUT)
  delete-user-image                                -> user-delete-image

`me` owns GET, PATCH and PUT on /users/me/ through DRF's action mapping, rather
than a separate update-profile path.

There is deliberately no `create` action, so POST /users/ is unmapped. Public
self-registration lives at /api/v1/auth/register/ (UserViewSet.register, which
is AllowAny); an admin creating an account uses /users/invite/, which never sets
a password. Mapping public registration onto POST /users/ would have made an
admin-looking collection write anonymous.
"""

from rest_framework.routers import SimpleRouter

from user.adapter.views.user_viewsets import UserViewSet

router = SimpleRouter()
router.register(r"users", UserViewSet, basename="user")

urlpatterns = router.urls
