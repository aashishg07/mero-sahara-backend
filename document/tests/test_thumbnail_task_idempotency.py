"""process_file_thumbnail idempotency — the existing suite covered generation
but never a second run.

Also pins the deliberate difference from user/tasks/images.py: the original
upload is never rewritten, because FileData.file_hash is an integrity key over
the exact uploaded bytes and EXIF-stripping the original would break it.
"""

import io

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image

from document.models import FileData
from document.tasks.thumbnails import process_file_thumbnail


@pytest.fixture
def stored_image(db, test_user):
    buf = io.BytesIO()
    Image.new("RGB", (500, 400), (10, 200, 60)).save(buf, format="PNG")
    raw = buf.getvalue()
    path = default_storage.save("documents/hash-idem/pic.png", ContentFile(raw))
    file_data = FileData.objects.create(
        file_name="pic.png",
        mime_type="image/png",
        file_size=len(raw),
        storage_path=path,
        file_hash="hash-idem",
        uploaded_by=test_user,
    )
    return file_data, raw


@pytest.mark.django_db
class TestThumbnailIdempotency:
    def test_second_run_does_not_regenerate(self, stored_image):
        file_data, _ = stored_image
        process_file_thumbnail.apply(args=[file_data.id])
        file_data.refresh_from_db()
        first_path = file_data.thumbnail_path
        assert first_path

        process_file_thumbnail.apply(args=[file_data.id])

        file_data.refresh_from_db()
        assert file_data.thumbnail_path == first_path

    def test_original_bytes_are_never_rewritten(self, stored_image):
        """file_hash is an integrity key over the uploaded bytes."""
        file_data, raw = stored_image

        process_file_thumbnail.apply(args=[file_data.id])

        with default_storage.open(file_data.storage_path) as fh:
            assert fh.read() == raw

    def test_missing_row_is_not_an_error(self):
        result = process_file_thumbnail.apply(args=[999999])

        assert result.successful()

    def test_row_without_storage_path_is_skipped(self, db, test_user):
        file_data = FileData.objects.create(
            file_name="empty.png",
            mime_type="image/png",
            file_size=1,
            storage_path="",
            file_hash="no-path",
            uploaded_by=test_user,
        )

        result = process_file_thumbnail.apply(args=[file_data.id])

        assert result.successful()
        file_data.refresh_from_db()
        assert not file_data.thumbnail_path
