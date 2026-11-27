import pytest
from django.contrib.auth.models import Permission, User
from django.contrib.contenttypes.models import ContentType
from rest_framework.test import APIClient

from document.models import DocumentData, FileData
from user.models import UserProfile


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def test_user(db):
    """Create test user."""
    return User.objects.create_user(
        username="testuser", email="test@example.com", password="Test1234!"
    )


def _grant(user, codename, name):
    """
    Mirrors siteinfo/tests/conftest.py's permission-fixture pattern — document
    tests don't import across app test suites, so this is a local copy, not a
    shared import. RBAC codenames live on UserProfile's ContentType regardless
    of which app defines the permission (see rules/rbac.md).
    """
    ct = ContentType.objects.get_for_model(UserProfile)
    perm, _ = Permission.objects.get_or_create(
        codename=codename, content_type=ct, defaults={"name": name}
    )
    user.user_permissions.add(perm)
    return perm


@pytest.fixture
def document_create_permission(test_user):
    return _grant(test_user, "document_can_create", "Can create documents")


@pytest.fixture
def document_view_permission(test_user):
    return _grant(test_user, "document_can_view", "Can view documents")


@pytest.fixture
def sample_document(db, test_user):
    """Create sample document."""
    return DocumentData.objects.create(
        name="Test Document",
        title="Test",
        description="Test description",
        document_type="general",
        created_by=test_user,
    )


@pytest.fixture
def sample_file(db, test_user):
    """Create sample file."""
    return FileData.objects.create(
        file_name="test.pdf",
        mime_type="application/pdf",
        file_size=1024,
        storage_path="test/test.pdf",
        file_hash="abcd1234",
        uploaded_by=test_user,
    )
