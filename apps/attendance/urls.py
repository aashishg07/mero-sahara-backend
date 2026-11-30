from django.urls import path

from .views import AdminAttendanceViewSet, AttendanceViewSet

U = AttendanceViewSet.as_view
A = AdminAttendanceViewSet.as_view
urlpatterns = [
    path("tasks/<int:task_id>/work-sessions/", U({"get": "sessions"}), name="task-work-sessions"),
    path(
        "tasks/<int:task_id>/work-sessions/start/",
        U({"post": "session_start"}),
        name="task-work-session-start",
    ),
    path(
        "tasks/<int:task_id>/work-sessions/<int:session_id>/end/",
        U({"post": "session_end"}),
        name="task-work-session-end",
    ),
    path(
        "work-sessions/<int:session_id>/breaks/start/",
        U({"post": "break_start"}),
        name="work-break-start",
    ),
    path(
        "work-sessions/<int:session_id>/breaks/<int:break_id>/end/",
        U({"post": "break_end"}),
        name="work-break-end",
    ),
    path("tasks/<int:task_id>/working-hours/", U({"get": "hours"}), name="task-working-hours"),
    path(
        "tasks/<int:task_id>/working-hours/submit/",
        U({"post": "hours_submit"}),
        name="task-working-hours-submit",
    ),
    path(
        "tasks/<int:task_id>/working-hours/confirm/",
        U({"post": "hours_confirm"}),
        name="task-working-hours-confirm",
    ),
    path("admin/working-hours/", A({"get": "list"}), name="admin-working-hours"),
    path(
        "admin/tasks/<int:task_id>/working-hours/",
        A({"get": "task_hours"}),
        name="admin-task-working-hours",
    ),
    path(
        "admin/tasks/<int:task_id>/working-hours/approve/",
        A({"post": "approve"}),
        name="admin-working-hours-approve",
    ),
    path(
        "admin/tasks/<int:task_id>/working-hours/adjust/",
        A({"post": "adjust"}),
        name="admin-working-hours-adjust",
    ),
    path(
        "admin/tasks/<int:task_id>/working-hours/return/",
        A({"post": "return_hours"}),
        name="admin-working-hours-return",
    ),
]
