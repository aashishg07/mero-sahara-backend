"""Upload type is decided by the file's bytes, not the client's header.

Validation used to read file_obj.content_type — the Content-Type the client
wrote into its own multipart part. Anyone could therefore store any payload
under any permitted type, and the forged value was then persisted as
FileData.mime_type and used to decide whether to generate a thumbnail.
"""

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from document.models import FileData
from document.services.file_type import detect_mime


def _png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (1, 2, 3)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.django_db
class TestUploadTypeIsSniffed:
    def test_executable_disguised_as_png_is_rejected(
        self, api_client, test_user, document_create_permission
    ):
        api_client.force_authenticate(user=test_user)
        payload = SimpleUploadedFile(
            "totally_an_image.png",
            b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 128,  # DOS/PE header
            content_type="image/png",
        )

        response = api_client.post(reverse("file-list"), {"file": payload}, format="multipart")

        assert response.status_code == 400
        assert not FileData.objects.exists()

    def test_svg_declared_as_text_is_rejected(
        self, api_client, test_user, document_create_permission
    ):
        """Stored-XSS vector: markup has no magic bytes, so "looks like text"
        is not enough to accept something as text/plain."""
        api_client.force_authenticate(user=test_user)
        payload = SimpleUploadedFile(
            "notes.txt",
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            content_type="text/plain",
        )

        response = api_client.post(reverse("file-list"), {"file": payload}, format="multipart")

        assert response.status_code == 400
        assert not FileData.objects.exists()

    def test_response_does_not_echo_the_claimed_type(
        self, api_client, test_user, document_create_permission
    ):
        api_client.force_authenticate(user=test_user)
        payload = SimpleUploadedFile(
            "x.png", b"MZ\x90\x00" + b"\x00" * 64, content_type="image/png<script>"
        )

        response = api_client.post(reverse("file-list"), {"file": payload}, format="multipart")

        assert response.status_code == 400
        assert "<script>" not in str(response.data)

    def test_stored_mime_type_is_the_detected_one(
        self, api_client, test_user, document_create_permission
    ):
        """A genuine PNG mislabelled as PDF is still stored as image/png."""
        api_client.force_authenticate(user=test_user)
        payload = SimpleUploadedFile(
            "mislabelled.pdf", _png_bytes(), content_type="application/pdf"
        )

        response = api_client.post(reverse("file-list"), {"file": payload}, format="multipart")

        assert response.status_code == 201
        assert FileData.objects.get(id=response.data["id"]).mime_type == "image/png"

    def test_genuine_plain_text_still_accepted(
        self, api_client, test_user, document_create_permission
    ):
        api_client.force_authenticate(user=test_user)
        payload = SimpleUploadedFile(
            "notes.txt", b"just some ordinary notes\nsecond line\n", content_type="text/plain"
        )

        response = api_client.post(reverse("file-list"), {"file": payload}, format="multipart")

        assert response.status_code == 201


class TestDetectMime:
    """Unit-level: no DB, no HTTP."""

    @pytest.mark.parametrize(
        "content,declared,expected",
        [
            (b"%PDF-1.4 body", "application/pdf", "application/pdf"),
            (b"plain words only", "text/plain", "text/plain"),
            (b"<html><body>hi</body></html>", "text/plain", None),
            (b"<svg/>", "text/plain", None),
            (b"plain words only", "application/pdf", None),
            (b"\x00\x01\x02binary junk", "text/plain", None),
        ],
    )
    def test_detection(self, content, declared, expected):
        assert detect_mime(io.BytesIO(content), declared=declared) == expected

    def test_read_position_is_restored(self):
        stream = io.BytesIO(b"%PDF-1.4 body")
        detect_mime(stream, declared="application/pdf")
        assert stream.tell() == 0

    def test_png_detected_regardless_of_declared_type(self):
        assert detect_mime(io.BytesIO(_png_bytes()), declared="text/plain") == "image/png"
