"""
SiteInfo image post-processing — logo and generic assets.

Mirrors user/tasks/images.py::process_profile_image: EXIF-strip + resize run
in Celery, not inline, so an upload response never blocks on PIL work. Unlike
a profile photo there is no separate thumbnail field here — the resized image
overwrites the same field in place, since each row (SiteInfo.app_logo,
SiteInfoAsset.file) only ever needs to hold one image.

Both reuse ImageService.remove_exif + generate_thumbnail exactly as they are.
ImageService itself now preserves transparency (RGBA/LA/palette-with-transparency
inputs re-encode as PNG instead of being flattened to JPEG) — this shared
service change also benefits the profile-photo path, not just logos/assets.
"""

import logging

from celery import shared_task

from common.utils.image_service import ImageService
from siteinfo.models import SiteInfo, SiteInfoAsset

logger = logging.getLogger(__name__)

LOGO_MAX_SIZE = (512, 512)
ASSET_MAX_SIZE = (1024, 1024)


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def process_site_info_logo(self, site_info_id: int) -> None:
    """
    Strip EXIF and shrink-to-fit the uploaded logo in place.

    Idempotent: re-running against an already-processed image is a safe
    no-op past the first pass — generate_thumbnail's underlying
    Image.thumbnail() only ever shrinks, never upscales, so reprocessing an
    already-shrunk image just re-saves the same dimensions.
    """
    try:
        obj = SiteInfo.objects.only("id", "app_logo").get(pk=site_info_id)
    except SiteInfo.DoesNotExist:
        logger.info("process_site_info_logo: SiteInfo %s no longer exists", site_info_id)
        return

    if not obj.app_logo:
        return

    try:
        clean_image = ImageService.remove_exif(obj.app_logo)
        obj.app_logo.save(clean_image.name, clean_image, save=False)

        thumb_name, thumb_file = ImageService.generate_thumbnail(obj.app_logo, size=LOGO_MAX_SIZE)
        if thumb_file:
            obj.app_logo.save(thumb_name, thumb_file, save=False)

        obj.save(update_fields=["app_logo", "updated_at"])
        logger.info("Processed site info logo for site_info_id=%s", site_info_id)
    except Exception as exc:
        logger.warning("process_site_info_logo failed for site_info_id=%s, retrying", site_info_id)
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def process_site_info_asset(self, asset_id: int) -> None:
    """Strip EXIF and shrink-to-fit an uploaded SiteInfoAsset file in place. See process_site_info_logo."""
    try:
        obj = SiteInfoAsset.objects.only("id", "file").get(pk=asset_id)
    except SiteInfoAsset.DoesNotExist:
        logger.info("process_site_info_asset: SiteInfoAsset %s no longer exists", asset_id)
        return

    if not obj.file:
        return

    try:
        clean_image = ImageService.remove_exif(obj.file)
        obj.file.save(clean_image.name, clean_image, save=False)

        thumb_name, thumb_file = ImageService.generate_thumbnail(obj.file, size=ASSET_MAX_SIZE)
        if thumb_file:
            obj.file.save(thumb_name, thumb_file, save=False)

        obj.save(update_fields=["file", "updated_at"])
        logger.info("Processed site info asset for asset_id=%s", asset_id)
    except Exception as exc:
        logger.warning("process_site_info_asset failed for asset_id=%s, retrying", asset_id)
        raise self.retry(exc=exc)
