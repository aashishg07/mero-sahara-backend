"""Regression tests for partial document updates.

Two bugs used to live here, both silent:

1. update_document rebuilt a full DocumentDataEntity from the request dict, so
   a body omitting `name` produced name=None and __post_init__ raised
   "Document name is required" — every partial update 400'd.
2. The repository then issued an unconditional UPDATE of every column from that
   entity, so any field not sent was overwritten with NULL.

Neither was covered: document/tests only asserted 401s.
"""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from document.db.repository.document_data_repo import DocumentDataRepository
from document.db.repository.file_data_repo import FileDataRepository
from document.domain.entity.document_data_entity import UpdateDocumentDataEntity
from document.domain.usecase.document_data_usecase import DocumentDataUseCase
from document.models import DocumentData


@pytest.fixture
def usecase():
    return DocumentDataUseCase(DocumentDataRepository(), FileDataRepository())


@pytest.mark.django_db
class TestPartialUpdate:
    def test_update_without_name_does_not_raise(self, usecase, sample_document):
        """Bug 1: omitting `name` used to hit the strict entity's validation."""
        result = usecase.update_document(
            sample_document.id, UpdateDocumentDataEntity(title="New Title")
        )
        assert result.title == "New Title"

    def test_update_preserves_untouched_fields(self, usecase, sample_document):
        """Bug 2: unsent fields used to be overwritten with NULL."""
        usecase.update_document(sample_document.id, UpdateDocumentDataEntity(title="New Title"))

        sample_document.refresh_from_db()
        assert sample_document.title == "New Title"
        assert sample_document.name == "Test Document"
        assert sample_document.description == "Test description"
        assert sample_document.document_type == "general"

    def test_update_writes_only_the_supplied_column(self, usecase, sample_document):
        """The UPDATE should name the changed column and updated_at, nothing else."""
        with CaptureQueriesContext(connection) as ctx:
            usecase.update_document(sample_document.id, UpdateDocumentDataEntity(title="New Title"))

        updates = [q["sql"] for q in ctx.captured_queries if q["sql"].startswith("UPDATE")]
        assert len(updates) == 1
        sql = updates[0]
        assert "title" in sql
        assert "updated_at" in sql
        for column in ("description", "document_type", '"name"'):
            assert column not in sql, f"{column} should not be written: {sql}"

    def test_empty_update_issues_no_update_statement(self, usecase, sample_document):
        """Nothing supplied means nothing to write."""
        with CaptureQueriesContext(connection) as ctx:
            usecase.update_document(sample_document.id, UpdateDocumentDataEntity())

        updates = [q["sql"] for q in ctx.captured_queries if q["sql"].startswith("UPDATE")]
        assert updates == []

    def test_update_can_change_every_field(self, usecase, sample_document):
        usecase.update_document(
            sample_document.id,
            UpdateDocumentDataEntity(
                name="Renamed",
                title="T2",
                description="D2",
                document_type="report",
            ),
        )

        sample_document.refresh_from_db()
        assert sample_document.name == "Renamed"
        assert sample_document.title == "T2"
        assert sample_document.description == "D2"
        assert sample_document.document_type == "report"

    def test_update_returns_timestamps(self, usecase, sample_document):
        """created_at/updated_at are entity fields now, not missing attributes."""
        result = usecase.update_document(
            sample_document.id, UpdateDocumentDataEntity(title="New Title")
        )
        assert result.created_at is not None
        assert result.updated_at is not None


@pytest.mark.django_db
class TestUpdateSerializer:
    def test_partial_body_leaves_unsupplied_fields_none(self):
        """The repo skips fields that are None, so unsupplied must arrive as None.

        If the serializer ever hands back DRF's `empty` sentinel instead, the
        repo's `value is not None` guard would write the sentinel to the
        database. This test pins that contract.
        """
        from document.adapter.serializers.document_data_serializers import (
            UpdateDocumentDataSerializer,
        )

        serializer = UpdateDocumentDataSerializer(data={"title": "only this"})
        assert serializer.is_valid(), serializer.errors

        entity = serializer.validated_data
        assert isinstance(entity, UpdateDocumentDataEntity)
        assert entity.title == "only this"
        assert entity.name is None
        assert entity.description is None
        assert entity.document_type is None

    def test_data_is_json_serializable_dict(self):
        """create_log() takes a dict; validated_data is a dataclass."""
        from document.adapter.serializers.document_data_serializers import (
            UpdateDocumentDataSerializer,
        )

        serializer = UpdateDocumentDataSerializer(data={"title": "only this"})
        assert serializer.is_valid(), serializer.errors
        assert isinstance(serializer.data, dict)


@pytest.mark.django_db
class TestUpdateMissingDocument:
    def test_update_unknown_id_raises_not_found(self, usecase):
        from document.domain.error.errors import DocumentDataNotFoundException

        with pytest.raises(DocumentDataNotFoundException):
            usecase.update_document(999999, UpdateDocumentDataEntity(title="x"))

    def test_soft_deleted_document_is_not_updatable(self, usecase, sample_document):
        from document.domain.error.errors import DocumentDataNotFoundException

        DocumentData.objects.filter(id=sample_document.id).update(is_deleted=True)
        with pytest.raises(DocumentDataNotFoundException):
            usecase.update_document(sample_document.id, UpdateDocumentDataEntity(title="x"))
