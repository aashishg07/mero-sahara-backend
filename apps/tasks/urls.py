from django.urls import path

from .views import AdminTaskViewSet, ParentTaskViewSet, TaskViewSet

T = TaskViewSet.as_view
A = AdminTaskViewSet.as_view
P = ParentTaskViewSet.as_view
urlpatterns = [
    path("tasks/", T({"get": "list"}), name="tasks"),
    path("tasks/<int:pk>/", T({"get": "retrieve"}), name="task-detail"),
    path("tasks/<int:pk>/events/", T({"get": "events"}), name="task-events"),
    path(
        "tasks/<int:pk>/attachments/",
        T({"get": "attachments", "post": "attachments"}),
        name="task-attachments",
    ),
    path("tasks/<int:pk>/acknowledge/", T({"post": "acknowledge"}), name="task-acknowledge"),
    path("tasks/<int:pk>/decline/", T({"post": "decline"}), name="task-decline"),
    path("tasks/<int:pk>/arrive/", T({"post": "arrive"}), name="task-arrive"),
    path("tasks/<int:pk>/start-trip/", T({"post": "start_trip"}), name="task-start-trip"),
    path("tasks/<int:pk>/location/", T({"post": "location"}), name="task-location"),
    path("tasks/<int:pk>/tracking/", T({"get": "tracking"}), name="task-tracking"),
    path(
        "tasks/<int:pk>/confirm-arrival/",
        T({"post": "confirm_arrival"}),
        name="task-confirm-arrival",
    ),
    path("tasks/<int:pk>/start/", T({"post": "start"}), name="task-start"),
    path("tasks/<int:pk>/pause/", T({"post": "pause"}), name="task-pause"),
    path("tasks/<int:pk>/resume/", T({"post": "resume"}), name="task-resume"),
    path("tasks/<int:pk>/complete/", T({"post": "complete"}), name="task-complete"),
    path("tasks/<int:pk>/confirm/", T({"post": "confirm"}), name="task-confirm"),
    path("tasks/<int:pk>/cancel/", T({"post": "cancel"}), name="task-cancel"),
    path("tasks/<int:pk>/dispute/", T({"post": "dispute"}), name="task-dispute"),
    # Assistant-namespaced aliases (SRS §8.6 "assistant/tasks")
    path("assistant/tasks/", T({"get": "list"}), name="assistant-tasks"),
    path("assistant/tasks/<int:pk>/", T({"get": "retrieve"}), name="assistant-task-item"),
    path(
        "assistant/tasks/<int:pk>/acknowledge/",
        T({"post": "acknowledge"}),
        name="assistant-task-acknowledge",
    ),
    path(
        "assistant/tasks/<int:pk>/decline/", T({"post": "decline"}), name="assistant-task-decline"
    ),
    path("parents/<int:pk>/tasks/", P({"get": "tasks"}), name="parent-tasks"),
    path("parents/<int:pk>/timeline/", P({"get": "timeline"}), name="parent-timeline"),
    path("admin/tasks/", A({"get": "list"}), name="admin-tasks"),
    path("admin/tasks/<int:pk>/", A({"get": "retrieve"}), name="admin-task-item"),
    path("admin/tasks/<int:pk>/schedule/", A({"post": "schedule"}), name="admin-task-schedule"),
    path("admin/tasks/<int:pk>/cancel/", A({"post": "cancel"}), name="admin-task-cancel"),
    path("admin/tasks/<int:pk>/complete/", A({"post": "complete"}), name="admin-task-complete"),
    path("admin/tasks/<int:pk>/dispute/", A({"post": "dispute"}), name="admin-task-dispute"),
    path(
        "admin/tasks/<int:pk>/resolve-dispute/",
        A({"post": "resolve_dispute"}),
        name="admin-task-resolve",
    ),
    path(
        "admin/tasks/<int:pk>/attachments/",
        A({"get": "attachments", "post": "attachments"}),
        name="admin-task-attachments",
    ),
    path("admin/tasks/<int:pk>/locations/", A({"get": "locations"}), name="admin-task-locations"),
]
