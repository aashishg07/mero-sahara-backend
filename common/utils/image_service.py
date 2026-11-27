import io
import logging
import os

from django.core.files.base import ContentFile
from PIL import Image

logger = logging.getLogger(__name__)


def _has_transparency(image: Image.Image) -> bool:
    """RGBA/LA carry an alpha channel directly; a palette ("P") image only
    has one if it declares a transparency index in its info dict — most
    exported-as-PNG logos/icons are one of these three, so both are checked."""
    if image.mode in ("RGBA", "LA"):
        return True
    return image.mode == "P" and "transparency" in image.info


class ImageService:
    """
    Shared image post-processing: EXIF strip + resize. Used wherever an
    uploaded image needs its metadata scrubbed and/or a bounded size
    generated — profile photos (user/), branding/assets (siteinfo/), and
    document file uploads (document/) all call this rather than each
    reimplementing PIL handling. Callers dispatch these via Celery (see
    user/tasks/images.py, siteinfo/tasks.py) — PIL work never runs inline in
    a request/response cycle.
    """

    @staticmethod
    def remove_exif(image_field):
        try:
            img = Image.open(image_field)
            transparent = _has_transparency(img)
            mode = "RGBA" if transparent else img.mode
            img_without_exif = Image.new(mode, img.size)
            img_without_exif.putdata(list(img.convert(mode).getdata()))

            name, _ = os.path.splitext(os.path.basename(image_field.name))
            buffer = io.BytesIO()
            if transparent:
                # Keep the alpha channel — a JPEG re-encode below would
                # flatten it to a solid background, losing it permanently.
                img_without_exif.save(buffer, format="PNG")
                out_name = f"{name}.png"
            else:
                if img_without_exif.mode in ("RGBA", "P"):
                    img_without_exif = img_without_exif.convert("RGB")
                img_without_exif.save(buffer, format="JPEG", quality=95)
                out_name = f"{name}.jpg"

            return ContentFile(buffer.getvalue(), name=out_name)
        except Exception as e:
            logger.error(f"EXIF removal failed: {e}")
            return image_field

    @staticmethod
    def generate_thumbnail(image_field, size=(200, 150)):
        try:
            image = Image.open(image_field.file)
            transparent = _has_transparency(image)
            if transparent:
                image = image.convert("RGBA")
            image.thumbnail(size, Image.LANCZOS)

            name, _ = os.path.splitext(os.path.basename(image_field.name))
            buffer = io.BytesIO()
            if transparent:
                thumb_name = f"{name}_thumb.png"
                image.save(buffer, format="PNG")
            else:
                thumb_name = f"{name}_thumb.jpg"
                image.save(buffer, format="JPEG", quality=85)
            buffer.seek(0)

            return thumb_name, ContentFile(buffer.read())
        except Exception as e:
            logger.error(f"Thumbnail generation failed: {e}")
            return None, None
