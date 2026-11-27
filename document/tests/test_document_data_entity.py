import pytest

from common.exceptions import ValidationException
from document.domain.entity.document_data_entity import DocumentDataEntity


def test_document_data_entity_creation_valid():
    """Valid document entity creation."""
    entity = DocumentDataEntity(
        name="Test Doc",
        title="Test",
        created_by_id=1,
    )
    assert entity.name == "Test Doc"
    assert entity.title == "Test"


def test_document_data_entity_requires_name():
    """Document name is required."""
    with pytest.raises(ValidationException):
        DocumentDataEntity(name="", created_by_id=1)


def test_document_data_entity_rejects_unknown_fields():
    """
    Documents carry no scope of their own any more.

    They used to have their own scope_type/scope_id — a second scoping
    vocabulary unrelated to RBAC's `UserRole.scope_type`/`scope_id`, filtered
    from query parameters and so isolating nothing. This pins that the fields
    are gone rather than merely unused, so a fork reintroducing tenancy does
    it deliberately (a real FK to the owning entity) instead of resurrecting
    the old shape. See docs/USER_SCOPE.md.
    """
    with pytest.raises(TypeError):
        DocumentDataEntity(name="Test", created_by_id=1, scope_type="project")


def test_document_data_entity_name_max_length():
    """Document name max 255 chars."""
    with pytest.raises(ValidationException):
        DocumentDataEntity(
            name="x" * 256,
            created_by_id=1,
        )
