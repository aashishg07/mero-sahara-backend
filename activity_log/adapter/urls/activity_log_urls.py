from rest_framework.routers import SimpleRouter

from activity_log.adapter.views.activity_log_viewsets import ActivityLogViewSet

# SimpleRouter, not DefaultRouter: DefaultRouter also registers an `api-root`
# index at its mount point, and every module's router mounts at api/v1/, so
# they would all claim that same name. drf-yasg already provides the index at
# /api/docs/ (DEBUG-only).
#
# basename="activity-log" is chosen so the router regenerates the url names this
# module already published (activity-log-list / -detail / -me) — only the paths
# change, so nothing that reverses them needs touching.
router = SimpleRouter()
router.register(r"activity-logs", ActivityLogViewSet, basename="activity-log")

urlpatterns = router.urls
