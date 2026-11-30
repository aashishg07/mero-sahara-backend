from django.urls import path

from .views import DeviceTokenViewSet, NotificationViewSet, PreferenceViewSet

urlpatterns = [
    path("notifications/", NotificationViewSet.as_view({"get": "list"}), name="notifications"),
    path(
        "notifications/read-all/",
        NotificationViewSet.as_view({"post": "mark_all_read"}),
        name="notifications-read-all",
    ),
    path(
        "notifications/<int:pk>/read/",
        NotificationViewSet.as_view({"post": "mark_read"}),
        name="notification-read",
    ),
    path(
        "notifications/preferences/",
        PreferenceViewSet.as_view({"get": "list", "put": "update_preference"}),
        name="notification-preferences",
    ),
    path(
        "notifications/devices/",
        DeviceTokenViewSet.as_view({"post": "register", "delete": "unregister"}),
        name="notification-devices",
    ),
]
