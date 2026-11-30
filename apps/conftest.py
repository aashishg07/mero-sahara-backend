"""Shared fixtures for the Mero Sahara domain tests."""

import itertools
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.accounts.models import AccountProfile
from apps.notifications import channels

User = get_user_model()
_counter = itertools.count(1)


@pytest.fixture(autouse=True)
def _isolation(settings):
    settings.SEND_EMAILS = False
    settings.SMS_BACKEND = "locmem"
    settings.PUSH_BACKEND = "locmem"
    settings.ALLOWED_SUPERUSER_IPS = []
    channels.sms_outbox.clear()
    channels.push_outbox.clear()


@pytest.fixture(autouse=True)
def _no_auth_throttle(monkeypatch):
    from rest_framework.throttling import SimpleRateThrottle

    monkeypatch.setattr(SimpleRateThrottle, "allow_request", lambda *a, **k: True)


@pytest.fixture
def make_user(db):
    def _make(
        user_type="customer",
        name=None,
        email=None,
        phone=None,
        verified=True,
        password="Passw0rd!x",
    ):
        n = next(_counter)
        email = email if email is not None else f"user{n}@example.com"
        phone = phone if phone is not None else f"+97798000{n:05d}"
        user = User.objects.create_user(username=f"u{n}", email=email, password=password)
        AccountProfile.objects.create(
            user=user,
            user_type=user_type,
            full_name=name or f"User {n}",
            phone_number=phone,
            is_phone_verified=verified,
            is_email_verified=verified,
        )
        return user

    return _make


@pytest.fixture
def client_for():
    def _client(user):
        c = APIClient()
        c.force_authenticate(user=user)
        return c

    return _client


@pytest.fixture
def anon():
    return APIClient()


@pytest.fixture
def staff_user(make_user):
    def _staff(*codes, superuser=False):
        from django.contrib.auth.models import Group, Permission

        user = make_user("admin")
        if superuser:
            user.is_superuser = True
            user.save(update_fields=["is_superuser"])
        group = Group.objects.create(name=f"g{user.pk}")
        group.permissions.set(
            Permission.objects.filter(content_type__app_label="accounts", codename__in=codes)
        )
        user.groups.add(group)
        return user

    return _staff


@pytest.fixture
def d():
    return Decimal


@pytest.fixture
def clock(monkeypatch):
    """Controllable server clock. Everything that stamps time goes through
    django.utils.timezone.now(), so patching it makes durations deterministic."""
    from datetime import timedelta as _td

    from django.utils import timezone

    class Clock:
        def __init__(self):
            self.t = timezone.now().replace(microsecond=0)

        def __call__(self):
            return self.t

        def advance(self, **kw):
            self.t = self.t + _td(**kw)
            return self.t

    c = Clock()
    monkeypatch.setattr(timezone, "now", c)
    return c


@pytest.fixture
def world(make_user, staff_user, client_for, db):
    """A launched platform: catalog, a family with a parent, a verified assistant, an admin."""
    from apps.tests import factories as f

    cat, svc, area = f.make_catalog()
    owner, family, parent = f.make_family(make_user)
    assistant = f.make_assistant(make_user, cat, area)
    admin = staff_user(*f.ALL_STAFF)
    return type(
        "World",
        (),
        {
            "cat": cat,
            "svc": svc,
            "area": area,
            "owner": owner,
            "family": family,
            "parent": parent,
            "assistant": assistant,
            "admin": admin,
            "c_owner": client_for(owner),
            "c_admin": client_for(admin),
            "c_asst": client_for(assistant.user),
        },
    )()
