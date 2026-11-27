import pytest
from django.contrib.auth.models import Permission, User
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from rest_framework.test import APIClient

from siteinfo.models import SiteInfo
from user.models import UserProfile


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture(autouse=True)
def _clear_siteinfo_cache():
    """
    SiteInfoRepository.load() caches the singleton (Redis in prod, whatever CACHES
    resolves to under pytest). Without clearing per test, a value written in
    one test's DB transaction can leak into another test's read, since the
    cache isn't part of Django's per-test transaction rollback.
    """
    cache.delete("siteinfo:singleton")
    yield
    cache.delete("siteinfo:singleton")


@pytest.fixture
def make_user(db):
    """Mirrors user/tests/conftest.py's fixture of the same name — siteinfo
    tests don't import across app test suites, so this is a local copy."""

    def _make_user(username="siteinfouser", email="siteinfo@example.com", password="Info@1234"):
        user = User.objects.create_user(username=username, email=email, password=password)
        UserProfile.objects.create(user=user, username=user.username, email=user.email)
        return user

    return _make_user


@pytest.fixture
def siteinfo_update_permission():
    ct = ContentType.objects.get_for_model(UserProfile)
    perm, _ = Permission.objects.get_or_create(
        codename="siteinfo_can_update",
        content_type=ct,
        defaults={"name": "Can update site branding and self-signup toggle"},
    )
    return perm


@pytest.fixture
def site_info(db):
    """
    The singleton row, with predictable values for assertions.

    update_or_create rather than create(): migrations/0002_seed_site_info.py
    already seeded pk=1 in the real (migrated) test DB before any test's
    transaction starts, so a plain create(pk=1, ...) here would collide with
    it (duplicate primary key) — this overwrites that row's values for the
    duration of the test instead.
    """
    obj, _ = SiteInfo.objects.update_or_create(
        pk=1,
        defaults={
            "app_name": "Test App",
            "org_name": "Test Org",
            "primary_color": "#112233",
            "button_color": "#445566",
            "allow_self_signup": True,
        },
    )
    return obj
