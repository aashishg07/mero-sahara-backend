"""Upload size limits: one env var per policy, and nginx kept above it.

Three separate claims, all previously untested because none of them existed:

- ``parse_nginx_size`` understands what an operator will actually type into
  ``NGINX_MAX_BODY_SIZE``.
- Django refuses to boot when that value drops below DOCUMENT_MAX_FILE_SIZE.
  This is what stops the two numbers from drifting, and drift is exactly what
  produced the state this replaced: a 500 MB cap in code, a 100M cap in the
  nginx samples, and a 50 MB FILE_SIZE_LIMIT env var nothing read.
- Image uploads have a size cap at all. Before, SafeImageField's only gate was
  "Pillow could open it".
"""

import io
import os
import subprocess
import sys

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image

from common.exceptions import PayloadTooLargeException
from common.utils import SafeImageField
from config.env_size import parse_nginx_size


def _image_upload(name="photo.png", pad=0):
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (1, 2, 3)).save(buf, format="PNG")
    return SimpleUploadedFile(name, buf.getvalue() + b"\x00" * pad, content_type="image/png")


class TestParseNginxSize:
    @pytest.mark.parametrize(
        "value,expected",
        [
            ("55m", 55 * 1024 * 1024),
            ("100M", 100 * 1024 * 1024),
            ("1024k", 1024 * 1024),
            ("1g", 1024**3),
            ("5000", 5000),
            (" 55M ", 55 * 1024 * 1024),
        ],
    )
    def test_accepts_nginx_size_literals(self, value, expected):
        assert parse_nginx_size(value) == expected

    def test_zero_means_unlimited_not_zero_bytes(self):
        """nginx reads `client_max_body_size 0` as "no limit"."""
        assert parse_nginx_size("0") is None

    @pytest.mark.parametrize("value", ["", "abc", "5x", "m", "-1", "5 m"])
    def test_rejects_anything_nginx_would_not_accept(self, value):
        with pytest.raises(ValueError):
            parse_nginx_size(value)


class TestBootRefusesInconsistentLimits:
    """The one guarantee that keeps nginx's cap and the app's cap in step.

    A subprocess because settings are evaluated once per interpreter — the
    check cannot be re-run in this one.
    """

    @staticmethod
    def _boot(**env):
        return subprocess.run(
            [sys.executable, "-c", "import django; django.setup()"],
            env={**os.environ, "DJANGO_SETTINGS_MODULE": "config.settings", **env},
            capture_output=True,
            text=True,
        )

    def test_nginx_cap_below_document_cap_fails_at_boot(self):
        result = self._boot(NGINX_MAX_BODY_SIZE="1m", DOCUMENT_MAX_FILE_SIZE=str(50 * 1024 * 1024))
        assert result.returncode != 0
        assert "NGINX_MAX_BODY_SIZE" in result.stderr

    def test_unparseable_nginx_cap_fails_at_boot(self):
        result = self._boot(NGINX_MAX_BODY_SIZE="fifty-ish")
        assert result.returncode != 0
        assert "NGINX_MAX_BODY_SIZE" in result.stderr

    def test_nginx_cap_above_document_cap_boots(self):
        result = self._boot(NGINX_MAX_BODY_SIZE="55m", DOCUMENT_MAX_FILE_SIZE=str(50 * 1024 * 1024))
        assert result.returncode == 0, result.stderr

    def test_unlimited_nginx_cap_boots(self):
        """`0` is unbounded, so it can never be "below" the application cap."""
        result = self._boot(NGINX_MAX_BODY_SIZE="0", DOCUMENT_MAX_FILE_SIZE=str(500 * 1024 * 1024))
        assert result.returncode == 0, result.stderr


class TestImageUploadSizeCap:
    @override_settings(MAX_IMAGE_UPLOAD_SIZE=64)
    def test_oversize_image_raises_413(self):
        with pytest.raises(PayloadTooLargeException) as exc:
            SafeImageField().run_validation(_image_upload(pad=4096))
        assert exc.value.status_code == 413

    @override_settings(MAX_IMAGE_UPLOAD_SIZE=64 * 1024)
    def test_image_within_limit_is_accepted(self):
        assert SafeImageField().run_validation(_image_upload()) is not None

    def test_limit_is_read_per_call_not_at_import(self):
        """A fork changing MAX_IMAGE_UPLOAD_SIZE must not need a reimport."""
        upload = _image_upload(pad=4096)
        with override_settings(MAX_IMAGE_UPLOAD_SIZE=64):
            with pytest.raises(PayloadTooLargeException):
                SafeImageField().run_validation(upload)
        upload.seek(0)
        with override_settings(MAX_IMAGE_UPLOAD_SIZE=64 * 1024):
            assert SafeImageField().run_validation(upload) is not None
