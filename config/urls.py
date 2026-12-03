import os
import re

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve
from drf_yasg import openapi
from drf_yasg.views import get_schema_view
from rest_framework import permissions

from common.health import LivenessView, ReadinessView
from showcase.views import EmailTemplatePreviewView, HomeView, MarkdownDocView, SamplePaginatedView

# Domain apps that expose HTTP routes (kept in one place so adding one is one line).
DOMAIN_URL_MODULES = [
    "audit",
    "accounts",
    "notifications",
    "services",
    "families",
    "parents",
    "invitations",
    "assistants",
    "service_requests",
    "tasks",
    "assignments",
    "attendance",
    "expenses",
    "compensation",
    "invoices",
    "payments",
    "reviews",
    "support",
    "emergencies",
    "reports",
]

schema_view = get_schema_view(
    openapi.Info(
        title="Mero Sahara API",
        default_version="v1",
        description="API documentation",
    ),
    public=True,
    permission_classes=[permissions.AllowAny],
)

urlpatterns = [
    path("", HomeView.as_view()),
    # Health probes — used by Docker/compose healthchecks and load balancers.
    path("health/", LivenessView.as_view(), name="health-live"),
    path("health/ready/", ReadinessView.as_view(), name="health-ready"),
    path("api/v1/sample/", SamplePaginatedView.as_view(), name="project-sample"),
    path("docs/<path:file_path>", MarkdownDocView.as_view(), name="markdown_doc"),
    path(
        "showcase/emails/<str:template_key>/",
        EmailTemplatePreviewView.as_view(),
        name="email-template-preview",
    ),
    path("admin/", admin.site.urls),
    # Authentication endpoints (separate from user module)
    path("api/v1/auth/", include("user.adapter.urls.auth_urls")),
    # User management endpoints
    path("api/v1/", include("user.adapter.urls.urls")),
    path("api/v1/", include("geodata.adapter.urls.federal_urls")),
    # RBAC endpoints
    path("api/v1/", include("user.adapter.urls.role_urls")),
    path("api/v1/", include("user.adapter.urls.permission_urls")),
    path("api/v1/", include("user.adapter.urls.user_role_urls")),
    # Activity log endpoints
    path("api/v1/", include("activity_log.adapter.urls.activity_log_urls")),
    # Document repository endpoints
    path("api/v1/", include("document.adapter.urls.urls")),
    # Site branding + self-signup toggle (DB-backed, runtime-editable)
    path("api/v1/site-info/", include("siteinfo.adapter.urls.urls")),
    # Mero Sahara domain APIs. Each module owns its own /api/v1/... paths.
    *[path("api/v1/", include(f"apps.{app}.urls")) for app in DOMAIN_URL_MODULES],
    # Optional app — remove this line, tenancy/, and its RBAC_SCOPE_MODELS
    # entries on a project with no tenancy needs.
    path("api/v1/", include("tenancy.adapter.urls.urls")),
]

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
# static() is a no-op when DEBUG is off. SERVE_MEDIA=True serves local uploads
# from Django anyway — for test hosts with no nginx/object storage (Render free
# tier). Not for real production: Django serving files is slow, and on Render
# the disk is wiped on every restart, so uploads are temporary there.
if not settings.DEBUG and os.environ.get("SERVE_MEDIA", "False") == "True":
    urlpatterns += [
        re_path(
            rf"^{re.escape(settings.MEDIA_URL.lstrip('/'))}(?P<path>.*)$",
            serve,
            {"document_root": settings.MEDIA_ROOT},
        )
    ]
urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)

# Profiling + interactive docs are DEBUG-only. silk/ and __debug__/ expose
# request bodies, SQL and settings, so they must never be routed in production.
if settings.DEBUG:
    urlpatterns += [
        path(
            "api/docs/",
            schema_view.with_ui("swagger", cache_timeout=0),
            name="schema-swagger-ui",
        ),
    ]

    # Routed separately from the docs above, and only when the packages are
    # actually installed: they ship in requirements-dev.txt, not in the runtime
    # list the Docker image installs. Swagger must stay reachable in a DEBUG
    # container that has no profilers.
    if "silk" in settings.PROFILING_APPS:
        urlpatterns += [path("silk/", include("silk.urls", namespace="silk"))]

    if "debug_toolbar" in settings.PROFILING_APPS:
        import debug_toolbar

        urlpatterns += [path("__debug__/", include(debug_toolbar.urls))]
