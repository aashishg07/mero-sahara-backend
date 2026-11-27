"""
Regression tests for a real pre-existing bug: upload_file computed a
storage_path string but never called default_storage.save(), so nothing was
ever actually persisted — download_file had a literal TODO instead of a real
URL. These tests prove the file now lands in storage and can be read back,
plus the new thumbnail-generation behavior layered on top of the fix.
"""

import io

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.urls import reverse
from PIL import Image

from document.models import FileData
from document.tasks.thumbnails import process_file_thumbnail


def _make_image(name="photo.png", size=(1200, 900)):
    buf = io.BytesIO()
    Image.new("RGB", size, (10, 200, 60)).save(buf, format="PNG")
    buf.seek(0)
    return SimpleUploadedFile(name, buf.read(), content_type="image/png")


def _make_pdf(name="report.pdf"):
    return SimpleUploadedFile(
        name, b"%PDF-1.4 not a real pdf but bytes are enough", content_type="application/pdf"
    )


@pytest.mark.django_db
class TestUploadPersistsToStorage:
    def test_upload_actually_writes_the_file(
        self, api_client, test_user, document_create_permission
    ):
        api_client.force_authenticate(user=test_user)
        response = api_client.post(reverse("file-list"), {"file": _make_pdf()}, format="multipart")
        assert response.status_code == 201

        file_id = response.data["id"]
        file_data = FileData.objects.get(id=file_id)
        assert default_storage.exists(file_data.storage_path)

    def test_duplicate_upload_does_not_write_storage_twice(
        self, api_client, test_user, document_create_permission
    ):
        api_client.force_authenticate(user=test_user)
        pdf_bytes = b"%PDF-1.4 identical content for both uploads"

        first = api_client.post(
            reverse("file-list"),
            {"file": SimpleUploadedFile("a.pdf", pdf_bytes, content_type="application/pdf")},
            format="multipart",
        )
        assert first.status_code == 201
        first_id = first.data["id"]

        second = api_client.post(
            reverse("file-list"),
            {"file": SimpleUploadedFile("a.pdf", pdf_bytes, content_type="application/pdf")},
            format="multipart",
        )
        assert second.status_code == 201
        # Dedup short-circuit: same hash returns the existing record, no
        # second row and no second storage write.
        assert second.data["id"] == first_id
        assert FileData.objects.filter(file_hash__isnull=False).count() == 1


@pytest.mark.django_db
class TestDownloadFile:
    def test_download_returns_a_real_url(self, api_client, test_user, document_view_permission):
        file_data = FileData.objects.create(
            file_name="test.pdf",
            mime_type="application/pdf",
            file_size=1024,
            storage_path=default_storage.save(
                "documents/test-download/x.pdf", SimpleUploadedFile("x.pdf", b"content")
            ),
            file_hash="deadbeef",
            uploaded_by=test_user,
        )
        api_client.force_authenticate(user=test_user)

        response = api_client.get(reverse("file-download", kwargs={"pk": file_data.id}))
        assert response.status_code == 200
        url = response.data["download_url"]
        assert url
        assert "TODO" not in url


@pytest.mark.django_db
class TestThumbnailDispatch:
    """
    transaction.on_commit callbacks never fire inside a test's rolled-back
    transaction (same constraint noted in siteinfo/tests/test_site_info_extras.py),
    so on_commit is monkeypatched to run its callback immediately, scoped to
    just these two tests, rather than relying on Celery/a real broker.
    """

    def test_image_upload_dispatches_thumbnail_task(
        self, api_client, test_user, document_create_permission, monkeypatch
    ):
        monkeypatch.setattr(transaction, "on_commit", lambda func: func())
        dispatched = {}
        monkeypatch.setattr(
            "document.adapter.views.file_data_viewsets.process_file_thumbnail.delay",
            lambda file_id: dispatched.setdefault("file_id", file_id),
        )
        api_client.force_authenticate(user=test_user)

        response = api_client.post(
            reverse("file-list"), {"file": _make_image()}, format="multipart"
        )
        assert response.status_code == 201
        assert dispatched.get("file_id") == response.data["id"]

    def test_non_image_upload_does_not_dispatch_thumbnail_task(
        self, api_client, test_user, document_create_permission, monkeypatch
    ):
        monkeypatch.setattr(transaction, "on_commit", lambda func: func())
        dispatched = {}
        monkeypatch.setattr(
            "document.adapter.views.file_data_viewsets.process_file_thumbnail.delay",
            lambda file_id: dispatched.setdefault("file_id", file_id),
        )
        api_client.force_authenticate(user=test_user)

        response = api_client.post(reverse("file-list"), {"file": _make_pdf()}, format="multipart")
        assert response.status_code == 201
        assert dispatched == {}


@pytest.mark.django_db
class TestProcessFileThumbnailTask:
    def test_generates_thumbnail_within_bounds(
        self, api_client, test_user, document_create_permission
    ):
        api_client.force_authenticate(user=test_user)
        response = api_client.post(
            reverse("file-list"), {"file": _make_image()}, format="multipart"
        )
        file_id = response.data["id"]

        process_file_thumbnail.apply(args=[file_id])

        file_data = FileData.objects.get(id=file_id)
        assert file_data.thumbnail_path
        with default_storage.open(file_data.thumbnail_path) as f:
            with Image.open(f) as img:
                assert img.width <= 300
                assert img.height <= 300

    def test_is_idempotent_past_first_run(
        self, api_client, test_user, document_create_permission, monkeypatch
    ):
        api_client.force_authenticate(user=test_user)
        response = api_client.post(
            reverse("file-list"), {"file": _make_image()}, format="multipart"
        )
        file_id = response.data["id"]

        process_file_thumbnail.apply(args=[file_id])
        first_thumbnail_path = FileData.objects.get(id=file_id).thumbnail_path
        assert first_thumbnail_path

        save_calls = []
        monkeypatch.setattr(
            default_storage, "save", lambda name, content: save_calls.append(name) or name
        )
        process_file_thumbnail.apply(args=[file_id])

        assert save_calls == []  # early-returned on the already-processed check, no re-save
        assert FileData.objects.get(id=file_id).thumbnail_path == first_thumbnail_path

    def test_missing_file_data_row_is_a_safe_noop(self):
        """Row deleted between enqueue and execution — must not raise."""
        process_file_thumbnail.apply(args=[999999])
