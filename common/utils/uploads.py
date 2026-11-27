"""Upload size enforcement.

Django rejects nothing here on its own: ``DATA_UPLOAD_MAX_MEMORY_SIZE``
explicitly exempts file fields, and ``FILE_UPLOAD_MAX_MEMORY_SIZE`` only picks
the memory-vs-disk upload handler. Every size limit in this project is an
explicit check, and this module holds the one for images so the three upload
paths (profile photo, SiteInfo logo, SiteInfo asset) cannot drift apart —
before this, none of them checked size at all.
"""

from django.conf import settings

from common.exceptions import PayloadTooLargeException


def ensure_image_within_limit(file_obj) -> None:
    """Reject an image upload larger than ``settings.MAX_IMAGE_UPLOAD_SIZE``.

    Read from settings on every call rather than captured at import, so a test
    (or a fork) can change the limit with ``override_settings``.

    Raises:
        PayloadTooLargeException: 413, with the limit stated in MB.
    """
    limit = settings.MAX_IMAGE_UPLOAD_SIZE
    size = getattr(file_obj, "size", None)
    if size is not None and size > limit:
        raise PayloadTooLargeException(f"Image exceeds the {limit // (1024 * 1024)}MB limit")
