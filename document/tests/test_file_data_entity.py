import pytest

from common.exceptions import ValidationException
from document.domain.entity.file_data_entity import FileDataEntity


def test_file_data_entity_creation_valid():
    """Valid file entity creation."""
    entity = FileDataEntity(
        file_name="test.pdf",
        mime_type="application/pdf",
        file_size=1024,
        storage_path="storage/test.pdf",
    )
    assert entity.file_name == "test.pdf"
    assert entity.file_size == 1024


def test_file_data_entity_requires_file_name():
    """File name is required."""
    with pytest.raises(ValidationException):
        FileDataEntity(
            file_name="",
            mime_type="application/pdf",
            file_size=1024,
            storage_path="storage/test.pdf",
        )


def test_file_data_entity_requires_mime_type():
    """MIME type is required."""
    with pytest.raises(ValidationException):
        FileDataEntity(
            file_name="test.pdf",
            mime_type="",
            file_size=1024,
            storage_path="storage/test.pdf",
        )


def test_file_data_entity_file_size_positive():
    """File size must be positive."""
    with pytest.raises(ValidationException):
        FileDataEntity(
            file_name="test.pdf",
            mime_type="application/pdf",
            file_size=0,
            storage_path="storage/test.pdf",
        )


def test_file_data_entity_requires_storage_path():
    """Storage path is required."""
    with pytest.raises(ValidationException):
        FileDataEntity(
            file_name="test.pdf",
            mime_type="application/pdf",
            file_size=1024,
            storage_path="",
        )
