import ipaddress

import pytest
from django.test import Client


@pytest.mark.django_db
class TestAdminIPRestrictionMiddleware:
    def test_dev_environment_is_never_restricted(self, settings):
        """
        Scoped to production only, deliberately — a developer must never be
        locked out of /admin/ on a local machine by an allowlist meant for
        prod traffic. Default PROJECT_ENVIRONMENT is "development".
        """
        settings.PROJECT_ENVIRONMENT = "development"
        settings.ALLOWED_SUPERUSER_IPS = [ipaddress.ip_network("10.0.0.0/24")]

        response = Client(REMOTE_ADDR="203.0.113.9").get("/admin/")
        assert response.status_code != 404

    def test_production_blocks_ip_off_allowlist(self, settings):
        settings.PROJECT_ENVIRONMENT = "production"
        settings.ALLOWED_SUPERUSER_IPS = [ipaddress.ip_network("10.0.0.0/24")]

        response = Client(REMOTE_ADDR="203.0.113.9").get("/admin/")
        assert response.status_code == 404

    def test_production_allows_ip_on_allowlist(self, settings):
        settings.PROJECT_ENVIRONMENT = "production"
        settings.ALLOWED_SUPERUSER_IPS = [ipaddress.ip_network("203.0.113.0/24")]

        response = Client(REMOTE_ADDR="203.0.113.9").get("/admin/")
        assert response.status_code != 404

    def test_production_with_empty_allowlist_is_a_no_op(self, settings):
        settings.PROJECT_ENVIRONMENT = "production"
        settings.ALLOWED_SUPERUSER_IPS = []

        response = Client(REMOTE_ADDR="203.0.113.9").get("/admin/")
        assert response.status_code != 404

    def test_non_admin_path_is_unaffected(self, settings):
        settings.PROJECT_ENVIRONMENT = "production"
        settings.ALLOWED_SUPERUSER_IPS = [ipaddress.ip_network("10.0.0.0/24")]

        response = Client(REMOTE_ADDR="203.0.113.9").get("/health/")
        assert response.status_code != 404
