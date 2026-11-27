"""
Profile image post-processing.

Previously this ran in a ``post_save`` signal on ``UserProfile``, which meant
blocking PIL work inside the request/response cycle and a ``save()`` re-entering
its own handler. It is now an explicit Celery task, per rules/architecture.md
(no signals for business logic) and rules/common-utils.md (long ops → Celery).
"""

import logging

from celery import shared_task

from common.utils.image_service import ImageService
from user.models import UserProfile

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def process_profile_image(self, profile_id: int) -> None:
    """
    Strip EXIF from a profile image and generate its thumbnail.

    Idempotent: returns early when a thumbnail already exists, so Celery
    retries and duplicate dispatches cannot double-process.
    """
    try:
        profile = UserProfile.objects.only("id", "image", "thumbnail").get(pk=profile_id)
    except UserProfile.DoesNotExist:
        # Profile deleted between enqueue and execution — nothing to do.
        logger.info("process_profile_image: profile %s no longer exists", profile_id)
        return

    if not profile.image:
        return
    if profile.thumbnail:
        # Already processed.
        return

    try:
        clean_image = ImageService.remove_exif(profile.image)
        profile.image.save(clean_image.name, clean_image, save=False)

        thumb_name, thumb_file = ImageService.generate_thumbnail(profile.image)
        if thumb_file:
            profile.thumbnail.save(thumb_name, thumb_file, save=False)

        profile.save(update_fields=["image", "thumbnail", "updated_at"])
        logger.info("Processed profile image for profile_id=%s", profile_id)
    except Exception as exc:
        logger.warning("process_profile_image failed for profile_id=%s, retrying", profile_id)
        raise self.retry(exc=exc)
