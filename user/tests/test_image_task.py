"""process_profile_image — previously untested.

This work used to run in a post_save signal, which meant blocking PIL inside
the request and a save() re-entering its own handler. As a Celery task the
properties that matter are: it is idempotent (a retry must not re-process), it
tolerates the row disappearing between enqueue and execution, and it bumps
updated_at when it does write.
"""

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from user.models import UserProfile
from user.tasks.images import process_profile_image


def _image_file(name="avatar.png", size=(600, 400)):
    buf = io.BytesIO()
    Image.new("RGB", size, (120, 60, 200)).save(buf, format="PNG")
    buf.seek(0)
    return SimpleUploadedFile(name, buf.read(), content_type="image/png")


@pytest.fixture
def profile_with_image(make_user):
    user = make_user(username="imgtask", email="imgtask@example.com")
    profile = UserProfile.objects.get(user=user)
    profile.image = _image_file()
    profile.save(update_fields=["image", "updated_at"])
    return profile


@pytest.mark.django_db
class TestProcessProfileImage:
    def test_generates_a_thumbnail(self, profile_with_image):
        result = process_profile_image.apply(args=[profile_with_image.pk])

        assert result.successful()
        profile_with_image.refresh_from_db()
        assert profile_with_image.thumbnail

    def test_bumps_updated_at(self, profile_with_image):
        before = profile_with_image.updated_at

        process_profile_image.apply(args=[profile_with_image.pk])

        profile_with_image.refresh_from_db()
        assert profile_with_image.updated_at > before

    def test_is_idempotent(self, profile_with_image):
        """A retry or duplicate dispatch must not re-process."""
        process_profile_image.apply(args=[profile_with_image.pk])
        profile_with_image.refresh_from_db()
        first_thumbnail = profile_with_image.thumbnail.name

        process_profile_image.apply(args=[profile_with_image.pk])

        profile_with_image.refresh_from_db()
        assert profile_with_image.thumbnail.name == first_thumbnail

    def test_missing_profile_is_not_an_error(self):
        """Deleted between enqueue and execution — must not retry forever."""
        result = process_profile_image.apply(args=[999999])

        assert result.successful()

    def test_profile_without_an_image_is_skipped(self, make_user):
        user = make_user(username="noimg", email="noimg@example.com")
        profile = UserProfile.objects.get(user=user)

        result = process_profile_image.apply(args=[profile.pk])

        assert result.successful()
        profile.refresh_from_db()
        assert not profile.thumbnail

    def test_thumbnail_is_not_larger_than_the_original(self, profile_with_image):
        """ImageService shrinks only — it never upscales."""
        process_profile_image.apply(args=[profile_with_image.pk])
        profile_with_image.refresh_from_db()

        with profile_with_image.thumbnail.open("rb") as fh:
            thumb = Image.open(fh)
            assert thumb.width <= 600 and thumb.height <= 400
