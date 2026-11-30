"""Organization / Project / Task routes.

Three separate routers, one per resource. Previously a single combined
urlpatterns list was mounted under three prefixes (organizations/, projects/,
tasks/), so every route existed three times and
/api/v1/tasks/organization-list/ resolved. Each route now exists once.

Task list/create are deliberately NOT the router's standard `list`/`create`.
They live only on the nested path below, because require_permission's
scope_from_url reads URL kwargs — a real /projects/{project_id}/tasks/ segment
is what makes them scope-checkable at all. Naming them list/create would have
made the router publish an unscoped GET /tasks/ that returns every project's
tasks, which is precisely the leak docs/USER_SCOPE.md warns about.

Retired names (folded into collection/detail routes by method):
  organization-add -> organization-list (POST)
  organization-edit / organization-delete -> organization-detail
  project-add -> project-list (POST)
  project-edit / project-delete -> project-detail
"""

from django.urls import path
from rest_framework.routers import SimpleRouter

from tenancy.adapter.views.tenancy_viewsets import (
    OrganizationViewSet,
    ProjectViewSet,
    TaskViewSet,
)

organization_router = SimpleRouter()
organization_router.register(r"organizations", OrganizationViewSet, basename="organization")

project_router = SimpleRouter()
project_router.register(r"projects", ProjectViewSet, basename="project")

# Only the detail half comes from the router (/tenancy-tasks/{pk}/).
task_router = SimpleRouter()
# Not "tasks": /api/v1/tasks/ belongs to the Mero Sahara task API (apps/tasks).
task_router.register(r"tenancy-tasks", TaskViewSet, basename="tenancy-task")

urlpatterns = [
    # Nested and scope-checked: project_id is a real URL kwarg.
    path(
        "projects/<int:project_id>/tasks/",
        TaskViewSet.as_view({"get": "task_list", "post": "task_add"}),
        name="task-list",
    ),
    *organization_router.urls,
    *project_router.urls,
    *task_router.urls,
]
