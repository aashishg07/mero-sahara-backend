"""
Document file thumbnail generation.

Mirrors user/tasks/images.py and siteinfo/tasks.py in shape (Celery, not
inline; idempotent; logs + retries on failure). Deliberately different in one
way: it never runs ImageService.remove_exif on the original upload. FileData
carries a file_hash used for dedup — mutating the original after the fact
would break that hash-to-content correspondence. Only a derived thumbnail is
generated; the original file in storage is never touched.
"""

import logging
import os

from celery import shared_task
from django.core.files.storage import default_storage

from common.utils.image_service import ImageService
from document.models import FileData

logger = logging.getLogger(__name__)

THUMBNAIL_SIZE = (300, 300)


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def process_file_thumbnail(self, file_id: int) -> None:
    """
    Generate a thumbnail for an image FileData row and record its path.

    Idempotent: returns early when thumbnail_path is already set, so Celery
    retries and duplicate dispatches cannot double-process.
    """
    try:
        file_data = FileData.objects.only("id", "storage_path", "file_hash", "thumbnail_path").get(
            pk=file_id
        )
    except FileData.DoesNotExist:
        # File deleted between enqueue and execution — nothing to do.
        logger.info("process_file_thumbnail: FileData %s no longer exists", file_id)
        return

    if not file_data.storage_path:
        return
    if file_data.thumbnail_path:
        # Already processed.
        return

    try:
        with default_storage.open(file_data.storage_path) as original:
            thumb_name, thumb_content = ImageService.generate_thumbnail(
                original, size=THUMBNAIL_SIZE
            )

        if not thumb_content:
            # ImageService already logged the underlying failure; nothing to
            # save, and this isn't a transient error worth retrying.
            return

        folder = f"documents/{file_data.file_hash}/thumbnails"
        thumbnail_path = default_storage.save(
            f"{folder}/{os.path.basename(thumb_name)}", thumb_content
        )

        file_data.thumbnail_path = thumbnail_path
        file_data.save(update_fields=["thumbnail_path", "updated_at"])
        logger.info("Processed thumbnail for file_id=%s", file_id)
    except Exception as exc:
        logger.warning("process_file_thumbnail failed for file_id=%s, retrying", file_id)
        raise self.retry(exc=exc)
