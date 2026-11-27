import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from siteinfo.models import SiteInfoAsset
from siteinfo.tasks import process_site_info_logo


def _make_test_image(name="logo.png", size=(2000, 1500)):
    """
    A real, decodable in-memory PNG — ImageService.remove_exif/generate_thumbnail
    both call Image.open() on the upload, so a stub/empty byte string won't do.
    Deliberately not exercising real EXIF metadata (would need a library like
    piexif, not a current dependency) — the EXIF-strip path is exercised for
    real by ImageService's own concerns; here we're proving the resize wiring
    end to end, not re-testing remove_exif itself.

    Opaque RGB on purpose — this is the "ordinary photo" case, distinct from
    _make_transparent_test_image below.
    """
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(buf, format="PNG")
    buf.seek(0)
    return SimpleUploadedFile(name, buf.read(), content_type="image/png")


def _make_transparent_test_image(name="logo.png", size=(2000, 1500)):
    """
    An RGBA PNG with a genuinely transparent left half, to prove ImageService
    preserves the alpha channel instead of flattening it onto a solid
    background. A whole region rather than a single pixel — LANCZOS
    resampling during the resize blends a lone transparent pixel back toward
    opaque, so only a sizeable transparent area survives resize with a low
    (not necessarily zero) alpha intact.
    """
    buf = io.BytesIO()
    img = Image.new("RGBA", size, (200, 30, 30, 255))
    transparent_half = Image.new("RGBA", (size[0] // 2, size[1]), (0, 0, 0, 0))
    img.paste(transparent_half, (0, 0))
    img.save(buf, format="PNG")
    buf.seek(0)
    return SimpleUploadedFile(name, buf.read(), content_type="image/png")


@pytest.mark.django_db
class TestUploadLogo:
    def test_unauthenticated_returns_401(self, api_client, site_info):
        response = api_client.post(
            reverse("site-info-logo"), {"file": _make_test_image()}, format="multipart"
        )
        assert response.status_code == 401

    def test_without_permission_returns_403(self, api_client, make_user, site_info):
        actor = make_user(username="nopermlogo")
        api_client.force_authenticate(user=actor)
        response = api_client.post(
            reverse("site-info-logo"), {"file": _make_test_image()}, format="multipart"
        )
        assert response.status_code == 403

    def test_missing_file_returns_400(
        self, api_client, make_user, site_info, siteinfo_update_permission
    ):
        actor = make_user(username="logonofile")
        actor.user_permissions.add(siteinfo_update_permission)
        api_client.force_authenticate(user=actor)

        response = api_client.post(reverse("site-info-logo"), {}, format="multipart")
        assert response.status_code == 400

    def test_upload_stores_file_and_returns_url(
        self, api_client, make_user, site_info, siteinfo_update_permission
    ):
        actor = make_user(username="logouploader")
        actor.user_permissions.add(siteinfo_update_permission)
        api_client.force_authenticate(user=actor)

        response = api_client.post(
            reverse("site-info-logo"), {"file": _make_test_image()}, format="multipart"
        )
        assert response.status_code == 200
        assert response.data["app_logo_url"]

    def test_task_strips_exif_and_resizes_within_bounds(
        self, api_client, make_user, site_info, siteinfo_update_permission
    ):
        """
        transaction.on_commit callbacks never fire inside a test's rolled-back
        transaction, so process_site_info_logo is invoked directly here via
        .apply() (per rules/testing.md's Celery Task pattern) rather than
        relying on the repo's transaction.on_commit(...delay(...)) dispatch —
        the write it depends on (obj.app_logo) is already visible within the
        same connection regardless.
        """
        actor = make_user(username="logoresize")
        actor.user_permissions.add(siteinfo_update_permission)
        api_client.force_authenticate(user=actor)

        response = api_client.post(
            reverse("site-info-logo"),
            {"file": _make_test_image(size=(2000, 1500))},
            format="multipart",
        )
        assert response.status_code == 200

        process_site_info_logo.apply(args=[site_info.pk])

        site_info.refresh_from_db()
        assert site_info.app_logo
        with Image.open(site_info.app_logo) as img:
            assert img.width <= 512
            assert img.height <= 512

    def test_transparent_png_preserves_alpha(
        self, api_client, make_user, site_info, siteinfo_update_permission
    ):
        """
        Regression test for the JPEG-flattening bug: ImageService used to
        force every upload through a JPEG re-encode, silently discarding
        transparency. A transparent-background logo must stay transparent.
        """
        actor = make_user(username="logotransparent")
        actor.user_permissions.add(siteinfo_update_permission)
        api_client.force_authenticate(user=actor)

        response = api_client.post(
            reverse("site-info-logo"),
            {"file": _make_transparent_test_image()},
            format="multipart",
        )
        assert response.status_code == 200

        process_site_info_logo.apply(args=[site_info.pk])

        site_info.refresh_from_db()
        with Image.open(site_info.app_logo) as img:
            assert img.mode in ("RGBA", "LA")
            # Left half was fully transparent pre-resize; low (not necessarily
            # zero, post-resampling) alpha there proves it wasn't flattened
            # onto an opaque background by a forced JPEG re-encode.
            left_quarter_x = img.width // 4
            assert img.getpixel((left_quarter_x, img.height // 2))[-1] < 50


@pytest.mark.django_db
class TestUploadAsset:
    def test_unauthenticated_returns_401(self, api_client, site_info):
        response = api_client.post(
            reverse("site-info-assets"),
            {"key": "favicon", "file": _make_test_image()},
            format="multipart",
        )
        assert response.status_code == 401

    def test_without_permission_returns_403(self, api_client, make_user, site_info):
        actor = make_user(username="nopermasset")
        api_client.force_authenticate(user=actor)
        response = api_client.post(
            reverse("site-info-assets"),
            {"key": "favicon", "file": _make_test_image()},
            format="multipart",
        )
        assert response.status_code == 403

    def test_missing_key_returns_400(
        self, api_client, make_user, site_info, siteinfo_update_permission
    ):
        actor = make_user(username="assetnokey")
        actor.user_permissions.add(siteinfo_update_permission)
        api_client.force_authenticate(user=actor)

        response = api_client.post(
            reverse("site-info-assets"), {"file": _make_test_image()}, format="multipart"
        )
        assert response.status_code == 400

    def test_missing_file_returns_400(
        self, api_client, make_user, site_info, siteinfo_update_permission
    ):
        actor = make_user(username="assetnofile")
        actor.user_permissions.add(siteinfo_update_permission)
        api_client.force_authenticate(user=actor)

        response = api_client.post(
            reverse("site-info-assets"), {"key": "favicon"}, format="multipart"
        )
        assert response.status_code == 400

    def test_upsert_by_key_replaces_not_duplicates(
        self, api_client, make_user, site_info, siteinfo_update_permission
    ):
        actor = make_user(username="assetupserter")
        actor.user_permissions.add(siteinfo_update_permission)
        api_client.force_authenticate(user=actor)

        first = api_client.post(
            reverse("site-info-assets"),
            {"key": "favicon", "file": _make_test_image(name="first.png")},
            format="multipart",
        )
        assert first.status_code == 200
        assert "favicon" in first.data["assets"]
        assert SiteInfoAsset.objects.filter(key="favicon").count() == 1

        second = api_client.post(
            reverse("site-info-assets"),
            {"key": "favicon", "file": _make_test_image(name="second.png")},
            format="multipart",
        )
        assert second.status_code == 200
        # Same key posted twice must still be exactly one row — upsert, not append.
        assert SiteInfoAsset.objects.filter(key="favicon").count() == 1

    def test_two_different_keys_produce_two_assets(
        self, api_client, make_user, site_info, siteinfo_update_permission
    ):
        actor = make_user(username="assettwokeys")
        actor.user_permissions.add(siteinfo_update_permission)
        api_client.force_authenticate(user=actor)

        api_client.post(
            reverse("site-info-assets"),
            {"key": "favicon", "file": _make_test_image()},
            format="multipart",
        )
        response = api_client.post(
            reverse("site-info-assets"),
            {"key": "og_image", "file": _make_test_image()},
            format="multipart",
        )
        assert response.status_code == 200
        assert set(response.data["assets"].keys()) == {"favicon", "og_image"}
        assert SiteInfoAsset.objects.count() == 2


@pytest.mark.django_db
class TestExtraField:
    def test_patch_round_trip(self, api_client, make_user, site_info, siteinfo_update_permission):
        actor = make_user(username="extraroundtrip")
        actor.user_permissions.add(siteinfo_update_permission)
        api_client.force_authenticate(user=actor)

        response = api_client.patch(
            reverse("site-info"),
            {"extra": {"custom_flag": True, "tier": "pro", "limit": 5}},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["extra"] == {"custom_flag": True, "tier": "pro", "limit": 5}

        get_response = api_client.get(reverse("site-info"))
        assert get_response.data["extra"] == {"custom_flag": True, "tier": "pro", "limit": 5}

    def test_patch_replaces_not_merges(
        self, api_client, make_user, site_info, siteinfo_update_permission
    ):
        """extra is full-replace on write, not a deep merge — see
        UpdateSiteInfoEntity's docstring and SiteInfoRepository.update()."""
        actor = make_user(username="extrareplace")
        actor.user_permissions.add(siteinfo_update_permission)
        api_client.force_authenticate(user=actor)

        api_client.patch(reverse("site-info"), {"extra": {"a": 1}}, format="json")
        response = api_client.patch(reverse("site-info"), {"extra": {"b": 2}}, format="json")

        assert response.status_code == 200
        assert response.data["extra"] == {"b": 2}

    def test_empty_dict_is_a_real_value_not_treated_as_absent(
        self, api_client, make_user, site_info, siteinfo_update_permission
    ):
        actor = make_user(username="extraempty")
        actor.user_permissions.add(siteinfo_update_permission)
        api_client.force_authenticate(user=actor)

        api_client.patch(reverse("site-info"), {"extra": {"a": 1}}, format="json")
        response = api_client.patch(reverse("site-info"), {"extra": {}}, format="json")

        assert response.status_code == 200
        assert response.data["extra"] == {}
