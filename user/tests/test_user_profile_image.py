"""A too-large profile photo answers 413, not 500.

The size check lives in SafeImageField.to_internal_value, which runs inside
`serializer.is_valid()` — i.e. inside the view, where nothing catches a stray
exception type. That is the exact shape rules/exceptions.md warns about: an
entity raising ValueError there becomes a 500 with the real cause only in the
logs. PayloadTooLargeException is a BaseApplicationException, so
custom_exception_handler converts it; this test is what proves the conversion
happens rather than assuming it.

Nothing capped profile photo size before — "Pillow could open it" was the whole
gate — so the limit itself (MAX_IMAGE_UPLOAD_SIZE) is also new here.
"""

import io

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework.test import APITestCase

from user.models import UserProfile


def _image_upload(pad=0):
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), (1, 2, 3)).save(buf, format="PNG")
    return SimpleUploadedFile("photo.png", buf.getvalue() + b"\x00" * pad, content_type="image/png")


class ProfileImageSizeLimitTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="photouser", email="photo@example.com", password="Photo@1234"
        )
        UserProfile.objects.get_or_create(user=self.user)
        self.client.force_authenticate(user=self.user)
        self.url = reverse("user-me")

    @override_settings(MAX_IMAGE_UPLOAD_SIZE=64)
    def test_oversize_image_returns_413(self):
        response = self.client.patch(
            self.url, {"image": _image_upload(pad=4096)}, format="multipart"
        )

        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.data["code"], 413)

    @override_settings(MAX_IMAGE_UPLOAD_SIZE=64 * 1024)
    def test_image_within_limit_is_accepted(self):
        response = self.client.patch(self.url, {"image": _image_upload()}, format="multipart")

        self.assertEqual(response.status_code, 200)
