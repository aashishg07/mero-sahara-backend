"""An oversize document upload answers 413, and the cap is exact.

DOCUMENT_MAX_FILE_SIZE is the only thing in the stack that enforces a size and
produces this API's own error shape. nginx caps the body too, but that is a
guard rail set above this value (see config/settings.py) and it answers with an
HTML page, so it must never be what a normal client hits.

413 rather than 400 is deliberate: an oversize upload is retryable with a
smaller file, a rejected MIME type is not, and a client should be able to tell
them apart without matching on the message. FileTooLargeException used to
inherit ValidationException and answer 400.
"""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from document.models import FileData


def _text_upload(size: int, name="notes.txt"):
    """A plain-text upload of exactly `size` bytes.

    Text, not an image: detect_mime accepts signature-less UTF-8 as text/plain
    when the client declares it, which keeps the payload exactly as long as
    asked without a format's header getting a say.
    """
    return SimpleUploadedFile(name, b"a" * size, content_type="text/plain")


@pytest.mark.django_db
class TestUploadSizeLimit:
    @override_settings(DOCUMENT_MAX_FILE_SIZE=1024)
    def test_oversize_upload_returns_413_and_stores_nothing(
        self, api_client, test_user, document_create_permission
    ):
        api_client.force_authenticate(user=test_user)

        response = api_client.post(
            reverse("file-list"), {"file": _text_upload(1025)}, format="multipart"
        )

        assert response.status_code == 413
        assert response.data["code"] == 413
        assert "message" in response.data
        assert not FileData.objects.exists()

    @override_settings(DOCUMENT_MAX_FILE_SIZE=1024)
    def test_upload_of_exactly_the_limit_is_accepted(
        self, api_client, test_user, document_create_permission
    ):
        """The check is `>`, so the limit itself is allowed.

        Worth pinning: nginx's own cap is deliberately set above this one
        partly so a file at exactly the limit isn't refused by the tier that
        cannot explain itself in JSON.
        """
        api_client.force_authenticate(user=test_user)

        response = api_client.post(
            reverse("file-list"), {"file": _text_upload(1024)}, format="multipart"
        )

        assert response.status_code == 201
        assert FileData.objects.count() == 1

    @override_settings(DOCUMENT_MAX_FILE_SIZE=1024)
    def test_size_is_checked_before_type(self, api_client, test_user, document_create_permission):
        """An oversize file of a forbidden type reports the size, not the type.

        Cheapest verdict first — and it means a client fixing one error at a
        time isn't told about the type of a file it is about to shrink anyway.
        """
        api_client.force_authenticate(user=test_user)
        payload = SimpleUploadedFile(
            "big.exe", b"MZ\x90\x00" + b"\x00" * 2048, content_type="application/octet-stream"
        )

        response = api_client.post(reverse("file-list"), {"file": payload}, format="multipart")

        assert response.status_code == 413
