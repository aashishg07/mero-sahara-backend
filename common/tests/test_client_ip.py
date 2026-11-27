import ipaddress
from unittest.mock import Mock

import pytest

from common.utils.client_ip import get_client_ip, is_ip_allowlisted


def _request(remote_addr="127.0.0.1", forwarded_for=None):
    request = Mock()
    request.META = {"REMOTE_ADDR": remote_addr}
    if forwarded_for is not None:
        request.META["HTTP_X_FORWARDED_FOR"] = forwarded_for
    return request


class TestGetClientIP:
    def test_uses_remote_addr_when_trusted_proxy_off(self, settings):
        settings.USE_TRUSTED_PROXY = False
        request = _request(remote_addr="10.0.0.5", forwarded_for="203.0.113.9")
        assert get_client_ip(request) == "10.0.0.5"

    def test_uses_forwarded_for_when_trusted_proxy_on(self, settings):
        settings.USE_TRUSTED_PROXY = True
        request = _request(remote_addr="10.0.0.5", forwarded_for="203.0.113.9, 10.0.0.1")
        assert get_client_ip(request) == "203.0.113.9"

    def test_falls_back_to_remote_addr_when_no_forwarded_header(self, settings):
        settings.USE_TRUSTED_PROXY = True
        request = _request(remote_addr="10.0.0.5")
        assert get_client_ip(request) == "10.0.0.5"


class TestIsIPAllowlisted:
    def test_empty_allowlist_is_a_no_op(self, settings):
        settings.ALLOWED_SUPERUSER_IPS = []
        assert is_ip_allowlisted("203.0.113.9") is True

    def test_ip_inside_allowlisted_cidr(self, settings):
        settings.ALLOWED_SUPERUSER_IPS = [ipaddress.ip_network("10.8.0.0/24")]
        assert is_ip_allowlisted("10.8.0.42") is True

    def test_ip_outside_allowlisted_cidr(self, settings):
        settings.ALLOWED_SUPERUSER_IPS = [ipaddress.ip_network("10.8.0.0/24")]
        assert is_ip_allowlisted("203.0.113.9") is False

    def test_exact_ip_match(self, settings):
        settings.ALLOWED_SUPERUSER_IPS = [ipaddress.ip_network("203.0.113.9/32")]
        assert is_ip_allowlisted("203.0.113.9") is True

    @pytest.mark.parametrize("garbage", ["", "not-an-ip", "999.999.999.999"])
    def test_malformed_ip_is_rejected(self, settings, garbage):
        settings.ALLOWED_SUPERUSER_IPS = [ipaddress.ip_network("10.8.0.0/24")]
        assert is_ip_allowlisted(garbage) is False
