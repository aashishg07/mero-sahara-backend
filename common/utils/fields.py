"""
Shared DRF serializer fields.
"""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from common.utils.uploads import ensure_image_within_limit


class SafeImageField(serializers.ImageField):
    """
    An ImageField that replaces DRF's generic Pillow-decode failure message
    with one naming the actually-supported formats.

    DRF's stock ImageField opens the upload with Pillow to confirm it's a
    real image; an unsupported format (e.g. HEIC/HEIF — no pillow-heif
    plugin is installed, and none should be added here: the goal is a clear
    rejection, not HEIC support) raises DRF's own
    "Upload a valid image. The file you uploaded was either not an image or
    a corrupted image." — accurate, but it never says what IS supported.

    That failure is raised as Django's own core ValidationError, not DRF's
    rest_framework.exceptions.ValidationError, at this layer — DRF only
    converts it to its own exception type further up, in run_validation().

    It also enforces MAX_IMAGE_UPLOAD_SIZE, before handing anything to Pillow:
    nothing capped image upload size at all before, so "Pillow could open it"
    was the entire gate on a profile photo. The size failure deliberately
    raises a 413 rather than this field's own 400 — see
    common/utils/uploads.py.
    """

    SUPPORTED_FORMATS = "JPEG, PNG, GIF, WEBP, BMP"

    def to_internal_value(self, data):
        # Before super(): decoding a large image is the expensive part, and the
        # size verdict does not depend on it.
        ensure_image_within_limit(data)
        try:
            return super().to_internal_value(data)
        except (serializers.ValidationError, DjangoValidationError):
            raise serializers.ValidationError(
                f"Unsupported file type. Supported formats: {self.SUPPORTED_FORMATS}."
            )
