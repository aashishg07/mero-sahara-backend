import pytest


@pytest.fixture(autouse=True)
def _no_superuser_ip_restriction(settings):
    """Default empty — tests here set ALLOWED_SUPERUSER_IPS explicitly per case."""
    settings.ALLOWED_SUPERUSER_IPS = []
