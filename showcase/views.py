import json
import os
from pathlib import Path

from django.conf import settings
from django.http import Http404
from django.shortcuts import render
from django.views.generic import TemplateView
from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from common.utils import get_email_branding_context
from common.utils.responses import APIResponse

# name shown/linked on the showcase page -> (template base under
# templates/email/, sample context matching exactly what the real Celery
# task in user/tasks/email.py passes, minus real recipient data).
EMAIL_TEMPLATE_SAMPLES = {
    "account-activation": (
        "account_activation",
        "Sent on self-registration — confirms the address before first login.",
        {
            "user_title": "sita_sharma",
            "email": "sita@example.com",
            "activation_link": "https://example.com/activate/Mg/sample-token/",
        },
    ),
    "password-reset": (
        "password_reset",
        "Sent from the forgot-password flow.",
        {
            "user": "sita_sharma",
            "reset_link": "https://example.com/reset-password/Mg/sample-token/",
            "expiry_minutes": 30,
        },
    ),
    "account-invite": (
        "account_invite",
        "Sent when an admin invites a user — no password ever travels by email.",
        {
            "user_title": "sita_sharma",
            "username": "sita_sharma",
            "set_password_link": "https://example.com/set-password/Mg/sample-token/",
            "inviter_name": "admin",
            "expiry_minutes": 30,
        },
    ),
}


class HomeView(TemplateView):
    """
    Landing page view displaying comprehensive information about the boilerplate.

    This page serves as the main entry point for developers to understand:
    - Boilerplate features and architecture
    - Available documentation
    - API response formats and validation
    - Quick links to important endpoints
    """

    def get(self, request, *args, **kwargs):
        template_name = "about.html"

        context = {
            # Core features
            "features": [
                {
                    "icon": "🔐",
                    "title": "Advanced Authentication",
                    "description": "JWT-based auth with token & cookie support, email verification, and password reset",
                },
                {
                    "icon": "🎯",
                    "title": "Scoped RBAC",
                    "description": "Role-Based Access Control, optionally scoped to any resource you register (organization, project, ...) — no fixed hierarchy",
                },
                {
                    "icon": "🏗️",
                    "title": "Clean Architecture",
                    "description": "Domain-Driven Design with clear separation of concerns and Hexagonal Architecture",
                },
                {
                    "icon": "🚀",
                    "title": "Production Ready",
                    "description": "Docker, PostgreSQL, Redis, Celery, and comprehensive error handling",
                },
            ],
            # Documentation files (located in project directory)
            "documentation": [
                {
                    "name": "Setup Guide",
                    "path": "SETUP.md",
                    "description": "Local and production deployment",
                },
                {
                    "name": "Architecture",
                    "path": "docs/ARCHITECTURE.md",
                    "description": "Clean Architecture patterns and guidelines",
                },
                {
                    "name": "Authentication",
                    "path": "docs/AUTHENTICATION.md",
                    "description": "JWT auth flows and implementation",
                },
                {
                    "name": "Permissions",
                    "path": "docs/PERMISSIONS.md",
                    "description": "RBAC system and scoped permissions",
                },
                {
                    "name": "User Scope",
                    "path": "docs/USER_SCOPE.md",
                    "description": "The data-filtering gap scoped RBAC does not close, and how to close it",
                },
                {
                    "name": "RBAC Client Contract",
                    "path": "docs/RBAC_CLIENT_CONTRACT.md",
                    "description": "What a frontend/mobile client sends and gets back for roles and permissions",
                },
                {
                    "name": "Common Module",
                    "path": "docs/COMMON_MODULE.md",
                    "description": "Shared utilities and helpers",
                },
                {
                    "name": "Exceptions",
                    "path": "docs/EXCEPTIONS.md",
                    "description": "Exception handling and error responses",
                },
                {
                    "name": "API Reference",
                    "path": "docs/API_REFERENCE.md",
                    "description": "Complete endpoint documentation",
                },
            ],
            # Real response shapes, as APIResponse actually emits them. These
            # used to show a {status, message, data} envelope that no endpoint
            # has ever returned — the landing page was documenting a contract
            # the code does not implement.
            "response_formats": {
                "success": json.dumps(
                    {
                        "user_id": 1,
                        "username": "john_doe",
                        "email": "john@example.com",
                        "is_active": True,
                        "message": "User retrieved successfully",
                    },
                    indent=2,
                ),
                "list": json.dumps(
                    {
                        "links": {"next": None, "previous": None},
                        "total_pages": 3,
                        "count": 27,
                        "current_page": 1,
                        "page_size": 10,
                        "results": [{"id": 1, "name": "Example"}],
                    },
                    indent=2,
                ),
                "lookup": json.dumps(
                    {
                        "links": {"next": None, "previous": None},
                        "total_pages": 1,
                        "count": 1,
                        "current_page": 1,
                        "page_size": 10,
                        "results": [{"id": 7, "label": "Apollo"}],
                    },
                    indent=2,
                ),
                "validation_error": json.dumps(
                    {
                        "message": "Validation failed",
                        "errors": {
                            "email": ["This field is required."],
                            "password": ["Password must be at least 8 characters."],
                        },
                    },
                    indent=2,
                ),
                "authentication_error": json.dumps(
                    {"message": "Authentication credentials were not provided.", "code": 401},
                    indent=2,
                ),
                "permission_error": json.dumps(
                    {"message": "You do not have permission to perform this action.", "code": 403},
                    indent=2,
                ),
                "not_found": json.dumps({"message": "Resource not found", "code": 404}, indent=2),
            },
            # Transactional email templates (templates/email/), previewed
            # in-browser via EmailTemplatePreviewView with sample data —
            # never real recipient data. See docs/COMMON_MODULE.md.
            "email_templates": [
                {"key": key, "description": description}
                for key, (_, description, _) in EMAIL_TEMPLATE_SAMPLES.items()
            ],
            # Quick links
            "quick_links": [
                {
                    "name": "Swagger API Docs",
                    "url": "/api/docs/",
                    "description": "Interactive API documentation",
                },
                {"name": "Admin Panel", "url": "/admin/", "description": "Django admin interface"},
                {
                    "name": "Silk Profiler",
                    "url": "/silk/",
                    "description": "Performance profiling and debugging",
                },
            ],
        }

        return render(request, template_name, context)


class SamplePaginatedView(APIView):
    """
    Sample payload for a fork to point its first frontend screen at.

    Static, public, and deliberately shaped like a dashboard response so the
    chart/table components have something to render before any real endpoint
    exists. Replace the whole thing per project — see
    docs/NEW_PROJECT_CHECKLIST.md.

    Note it returns a bare object, NOT the pagination envelope, despite the
    class name it has carried since being copied out of a real project. Do not
    treat it as an example of a list endpoint; `Paginator` is.
    """

    permission_classes = [AllowAny]

    @swagger_auto_schema(
        manual_parameters=[
            openapi.Parameter(
                "dashboard_type",
                openapi.IN_QUERY,
                description="Filter dashboard data by type",
                type=openapi.TYPE_STRING,
                enum=[
                    "all",
                    "stats",
                    "emissions",
                    "organizations",
                    "sectors",
                    "rankings",
                    "revenue",
                ],
            )
        ]
    )
    def get(self, request, *args, **kwargs):
        dashboard_type = request.query_params.get("dashboard_type", "all")

        dashboard_data = {
            "stats": [
                {"id": 1, "label": "Programmes", "value": 15},
                {"id": 2, "label": "Components", "value": 43},
                {"id": 3, "label": "Sectors", "value": 16},
                {"id": 4, "label": "Partners", "value": 32},
            ],
            "emissions_trend": [
                {"year": "2012", "Mobile": 60, "Desktop": 80},
                {"year": "2013", "Mobile": 50, "Desktop": 90},
                {"year": "2014", "Mobile": 70, "Desktop": 100},
            ],
            "emissions_composition": [
                {"id": 1, "name": "Wastewater (5D)", "value": 35},
                {"id": 2, "name": "Solid Waste (5A)", "value": 25},
                {"id": 3, "name": "Open Burning (5C)", "value": 20},
            ],
            "top_organizations": [
                {"id": 1, "label": "World Bank", "value": 7800000},
                {"id": 2, "label": "Palladium International Ltd (UK)", "value": 6200000},
                {"id": 3, "label": "ICIMOD", "value": 5400000},
            ],
            "sector_allocations": [
                {"id": 1, "name": "Health", "value": 49, "percentage": 52.13},
                {"id": 2, "name": "Economic Infrastructure", "value": 30, "percentage": 31.91},
                {"id": 3, "name": "Production Sector", "value": 15, "percentage": 15.96},
            ],
            "rankings": [
                {"id": 1, "label": "Hatuwagadhi", "value": 4},
                {"id": 2, "label": "Sandakpur", "value": 3},
                {"id": 3, "label": "Haldibari", "value": 2},
            ],
            "revenue": {
                "label": "Total Revenue",
                "value": "$1,250.00",
                "change": "+12.5%",
                "change_positive": True,
            },
        }

        # Filtering logic
        if dashboard_type == "all":
            return APIResponse.success(dashboard_data)

        # Map filter type to data key
        filter_map = {
            "stats": "stats",
            "emissions": "emissions_trend",
            "organizations": "top_organizations",
            "sectors": "sector_allocations",
            "rankings": "rankings",
            "revenue": "revenue",
        }

        data_key = filter_map.get(dashboard_type)
        if data_key:
            return APIResponse.success(dashboard_data[data_key])

        return APIResponse.success(dashboard_data)


class MarkdownDocView(TemplateView):
    """
    View to display markdown documentation files.

    Serves markdown files from the project directory for easy viewing in the browser.
    """

    def get(self, request, *args, **kwargs):
        # Get the file path from URL parameter
        file_path = kwargs.get("file_path", "")

        # Security: serve only README/SETUP at the root, or any *.md inside
        # docs/. Resolved against BASE_DIR and re-checked afterwards, so
        # traversal attempts ("docs/../../etc/passwd") cannot escape.
        # Derived from disk rather than hardcoded — a hardcoded list silently
        # 404s newly added docs, which is what happened previously.
        base_dir = Path(settings.BASE_DIR).resolve()
        docs_dir = base_dir / "docs"

        if file_path in ("README.md", "SETUP.md"):
            candidate = base_dir / file_path
            allowed_root = base_dir
        elif file_path.startswith("docs/") and file_path.endswith(".md"):
            candidate = base_dir / file_path
            allowed_root = docs_dir
        else:
            raise Http404("Documentation file not found")

        try:
            full_path = candidate.resolve(strict=True)
        except (OSError, RuntimeError):
            raise Http404("Documentation file not found")

        # Confirm the resolved path really is inside the permitted directory.
        if not full_path.is_relative_to(allowed_root) or not full_path.is_file():
            raise Http404("Documentation file not found")

        # Read the markdown file
        try:
            with open(full_path, encoding="utf-8") as f:
                content = f.read()
        except Exception:
            raise Http404("Could not read documentation file")

        # Escape content for safe JavaScript embedding
        content_json = json.dumps(content)

        context = {
            "content": content_json,
            "file_path": file_path,
            "title": os.path.basename(file_path).replace(".md", "").replace("_", " ").title(),
        }

        return render(request, "markdown_doc.html", context)


class EmailTemplatePreviewView(TemplateView):
    """
    Render one of `templates/email/*.html` in the browser, exactly as it
    would render in a real client, with real branding (SiteInfo) and
    fabricated sample data — no email is sent and no real user/token is
    ever involved.

    `template_key` is looked up in the fixed EMAIL_TEMPLATE_SAMPLES
    allow-list rather than taken as a raw template path, so this can never be
    used to render an arbitrary template from disk.
    """

    def get(self, request, *args, **kwargs):
        template_key = kwargs.get("template_key", "")
        sample = EMAIL_TEMPLATE_SAMPLES.get(template_key)
        if sample is None:
            raise Http404("Unknown email template")

        template_base, _description, sample_context = sample
        context = {**get_email_branding_context(), **sample_context}

        return render(request, f"email/{template_base}.html", context)
