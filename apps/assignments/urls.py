from django.urls import path

from .views import AdminAssignmentViewSet

A = AdminAssignmentViewSet.as_view
urlpatterns = [
    path(
        "admin/tasks/<int:pk>/eligible-assistants/",
        A({"get": "eligible"}),
        name="admin-task-eligible",
    ),
    path("admin/tasks/<int:pk>/assign/", A({"post": "assign"}), name="admin-task-assign"),
    path("admin/tasks/<int:pk>/reassign/", A({"post": "reassign"}), name="admin-task-reassign"),
]
