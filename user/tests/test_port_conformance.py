"""Every port is an ABC, and every implementation actually satisfies it.

Two port files in this module used `typing.Protocol` while the other eight used
`abc.ABC`, and both the architecture rules and docs/ARCHITECTURE.md mandate ABC.
Protocol is structural and optional, so nothing verified conformance — which is
how three gaps survived: a usecase calling send_account_invite_email that no
port declared, a @staticmethod implementing an instance method, and an off-port
public method with no callers.

With ABC, an unimplemented abstract method raises TypeError at construction, so
these tests are cheap: constructing the object *is* the assertion.
"""

import inspect

import pytest

from activity_log.db.repository.activity_log_repo import ActivityLogRepository
from document.db.repository.document_data_repo import DocumentDataRepository
from document.db.repository.file_data_repo import FileDataRepository
from geodata.db.repository.federal_repo import FederalRepo
from siteinfo.db.repository.site_info_repo import SiteInfoRepository
from tenancy.db.repository.tenancy_repo import (
    OrganizationRepository,
    OrganizationRoleRepository,
    ProjectRepository,
    TaskRepository,
)
from user.db.repository.auth_repo import AuthRepo, PasswordResetTokenRepo, TokenServiceRepo
from user.db.repository.permission_repo import PermissionRepository
from user.db.repository.user_repo import UserRepo
from user.db.repository.user_role_repo import UserRoleRepository
from user.domain.ports.notification_port import NotificationServicePort
from user.services.notifications import CeleryNotificationService

ALL_IMPLEMENTATIONS = [
    ActivityLogRepository,
    DocumentDataRepository,
    FileDataRepository,
    FederalRepo,
    SiteInfoRepository,
    OrganizationRepository,
    ProjectRepository,
    TaskRepository,
    OrganizationRoleRepository,
    AuthRepo,
    PasswordResetTokenRepo,
    TokenServiceRepo,
    PermissionRepository,
    UserRepo,
    UserRoleRepository,
    CeleryNotificationService,
]


@pytest.mark.parametrize("cls", ALL_IMPLEMENTATIONS, ids=lambda c: c.__name__)
def test_implementation_is_instantiable(cls):
    """A missing abstract method makes this raise TypeError."""
    assert cls() is not None


@pytest.mark.parametrize("cls", ALL_IMPLEMENTATIONS, ids=lambda c: c.__name__)
def test_implementation_declares_a_port(cls):
    """Ports are declared in the bases, not merely duck-typed.

    Protocol allowed a repo to satisfy a port without naming it, which meant
    nothing tied the two together for a reader or for enforcement.
    """
    port_bases = [b for b in cls.__mro__[1:] if b.__name__.endswith(("Port", "RepositoryPort"))]
    assert port_bases, f"{cls.__name__} names no port in its bases"


def test_no_port_uses_protocol():
    """Guard the standardisation: ABC everywhere, per rules/architecture.md.

    Matches real usage — a `class X(Protocol)` base or an import of it — rather
    than the bare word, which legitimately appears in prose explaining why the
    ports moved off Protocol in the first place.
    """
    import pathlib
    import re

    usage = re.compile(r"\(\s*Protocol\s*[,)]|\bimport\b[^\n]*\bProtocol\b")
    offenders = [
        str(path)
        for path in pathlib.Path(".").glob("*/domain/ports/*.py")
        if path.name != "__init__.py" and usage.search(path.read_text())
    ]
    assert offenders == [], f"Protocol reappeared in: {offenders}"


class TestNotificationPortIsSingular:
    """There used to be two different classes both named NotificationServicePort
    with disjoint method sets, one concrete class satisfying the union, and a
    fourth method (invite) declared by neither."""

    def test_all_four_emails_are_declared(self):
        declared = {
            name
            for name, _ in inspect.getmembers(NotificationServicePort, inspect.isfunction)
            if not name.startswith("_")
        }
        assert declared == {
            "send_welcome_email",
            "send_account_invite_email",
            "send_password_reset_email",
            "send_activation_email",
        }

    def test_the_invite_call_the_usecase_makes_is_on_the_port(self):
        """UserUseCase.invite_user calls this; previously no port declared it."""
        assert hasattr(NotificationServicePort, "send_account_invite_email")

    def test_celery_service_implements_it(self):
        assert isinstance(CeleryNotificationService(), NotificationServicePort)
