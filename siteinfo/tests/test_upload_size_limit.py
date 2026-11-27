"""Logo and asset uploads have a size cap.

Neither path goes through SafeImageField — both read straight off
``request.FILES`` — so the cap SafeImageField now enforces for profile photos
would have missed them entirely. Both are handed to Pillow in a Celery task
afterwards (siteinfo/tasks.py), which is what makes an uncapped upload here
worth a test of its own.
"""

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image


def _image(name="logo.png", pad=0):
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), (200, 30, 30)).save(buf, format="PNG")
    return SimpleUploadedFile(name, buf.getvalue() + b"\x00" * pad, content_type="image/png")


@pytest.fixture
def updater(api_client, make_user, siteinfo_update_permission):
    actor = make_user(username="sizelimituser")
    actor.user_permissions.add(siteinfo_update_permission)
    api_client.force_authenticate(user=actor)
    return api_client


@pytest.mark.django_db
class TestImageUploadSizeLimit:
    @override_settings(MAX_IMAGE_UPLOAD_SIZE=64)
    def test_oversize_logo_returns_413(self, updater, site_info):
        response = updater.post(
            reverse("site-info-logo"), {"file": _image(pad=4096)}, format="multipart"
        )

        assert response.status_code == 413
        assert response.data["code"] == 413

    @override_settings(MAX_IMAGE_UPLOAD_SIZE=64)
    def test_oversize_asset_returns_413(self, updater, site_info):
        response = updater.post(
            reverse("site-info-assets"),
            {"key": "favicon", "file": _image(pad=4096)},
            format="multipart",
        )

        assert response.status_code == 413

    @override_settings(MAX_IMAGE_UPLOAD_SIZE=64 * 1024)
    def test_logo_within_limit_is_accepted(self, updater, site_info):
        response = updater.post(reverse("site-info-logo"), {"file": _image()}, format="multipart")

        assert response.status_code == 200
