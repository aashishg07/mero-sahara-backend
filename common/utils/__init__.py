"""
Common Utilities Module

Provides utility functions, models, and helpers used across the application.
"""

from .client_ip import get_client_ip, is_ip_allowlisted
from .email_context import get_email_branding_context
from .fields import SafeImageField
from .image_service import ImageService
from .lookup import lookup_page
from .models import DateTimeStamp
from .pagination import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    MIN_PAGE_SIZE,
    CustomPagination,
    Paginator,
)
from .responses import (
    APIResponse,
)
from .routing import NUMERIC_PK
from .storage_url import absolute_storage_url
from .uploads import ensure_image_within_limit

__all__ = [
    # Models
    "DateTimeStamp",
    # Pagination
    "Paginator",
    "CustomPagination",
    "DEFAULT_PAGE_SIZE",
    "MAX_PAGE_SIZE",
    "MIN_PAGE_SIZE",
    # Responses
    "APIResponse",
    # Router detail-route pk constraint
    "NUMERIC_PK",
    # {id, label} projection every lookup endpoint is built on
    "lookup_page",
    # Email
    "get_email_branding_context",
    # Client IP / superuser allowlist
    "get_client_ip",
    "is_ip_allowlisted",
    # Image post-processing (EXIF strip + resize)
    "ImageService",
    # Image upload field with a friendly unsupported-format message
    "SafeImageField",
    # Image upload size cap (MAX_IMAGE_UPLOAD_SIZE), shared by every image path
    "ensure_image_within_limit",
    # Storage URL normalization (local relative -> absolute; S3/MinIO no-op)
    "absolute_storage_url",
]
