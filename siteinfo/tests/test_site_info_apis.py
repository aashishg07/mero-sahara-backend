import pytest
from django.urls import reverse

from siteinfo.db.repository.site_info_repo import SiteInfoRepository
from siteinfo.models import SiteInfo


@pytest.mark.django_db
class TestGetSiteInfo:
    def test_unauthenticated_returns_200(self, api_client, site_info):
        response = api_client.get(reverse("site-info"))
        assert response.status_code == 200
        assert response.data["app_name"] == "Test App"
        assert response.data["org_name"] == "Test Org"
        assert response.data["allow_self_signup"] is True

    def test_load_self_heals_with_non_none_defaults_if_row_missing(self, db):
        """
        Simulates the row being absent (the real DB always has it via
        migrations/0002_seed_site_info.py — this test bypasses that by
        deleting via the queryset, which unlike the instance's own
        delete()/NotImplementedError, is a bulk operation Django doesn't
        route through model method overrides).

        load() must self-heal with non-None defaults rather than ever
        exposing a null app_name/org_name — the direct regression test for
        the bug that motivated this app: an unset branding var used to
        render the literal string "None" in a live email.
        """
        SiteInfo.objects.filter(pk=1).delete()
        assert not SiteInfo.objects.filter(pk=1).exists()

        info = SiteInfoRepository.load()
        assert info.app_name
        assert info.org_name
        assert info.app_name != "None"
        assert info.org_name != "None"


@pytest.mark.django_db
class TestUpdateSiteInfo:
    def test_unauthenticated_returns_401(self, api_client, site_info):
        response = api_client.patch(reverse("site-info"), {"app_name": "New Name"})
        assert response.status_code == 401

    def test_authenticated_without_permission_returns_403(self, api_client, make_user, site_info):
        actor = make_user(username="nopermission")
        api_client.force_authenticate(user=actor)
        response = api_client.patch(reverse("site-info"), {"app_name": "New Name"})
        assert response.status_code == 403

    def test_permission_holder_can_update(
        self, api_client, make_user, site_info, siteinfo_update_permission
    ):
        actor = make_user(username="withpermission")
        actor.user_permissions.add(siteinfo_update_permission)
        api_client.force_authenticate(user=actor)

        response = api_client.patch(reverse("site-info"), {"app_name": "Renamed App"})
        assert response.status_code == 200
        assert response.data["app_name"] == "Renamed App"
        # Unspecified fields are untouched.
        assert response.data["org_name"] == "Test Org"

    def test_update_invalidates_cache(
        self, api_client, make_user, site_info, siteinfo_update_permission
    ):
        """A PATCH must be visible to the very next SiteInfoRepository.load() call —
        e.g. the next email sent, or the next registration attempt."""
        actor = make_user(username="withpermission2")
        actor.user_permissions.add(siteinfo_update_permission)
        api_client.force_authenticate(user=actor)

        assert SiteInfoRepository.load().app_name == "Test App"
        response = api_client.patch(reverse("site-info"), {"app_name": "Renamed Again"})
        assert response.status_code == 200
        assert SiteInfoRepository.load().app_name == "Renamed Again"

    def test_invalid_color_is_rejected(
        self, api_client, make_user, site_info, siteinfo_update_permission
    ):
        actor = make_user(username="withpermission3")
        actor.user_permissions.add(siteinfo_update_permission)
        api_client.force_authenticate(user=actor)

        response = api_client.patch(reverse("site-info"), {"primary_color": "not-a-color"})
        assert response.status_code == 400
