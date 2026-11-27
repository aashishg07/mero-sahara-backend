import dataclasses

from django.utils import timezone

from common.utils import Paginator
from document.domain.entity.document_data_entity import (
    DocumentDataEntity,
    UpdateDocumentDataEntity,
)
from document.domain.error.errors import DocumentDataNotFoundException
from document.domain.ports.document_data_port import DocumentDataRepositoryPort
from document.models import DocumentData, DocumentFile


class DocumentDataRepository(DocumentDataRepositoryPort):
    def create(self, entity: DocumentDataEntity) -> DocumentDataEntity:
        """Create document."""
        obj = DocumentData.objects.create(
            name=entity.name,
            title=entity.title,
            description=entity.description,
            document_type=entity.document_type,
            created_by_id=entity.created_by_id,
        )
        return self._to_entity(obj)

    def find_by_id(self, id: int) -> DocumentDataEntity | None:
        """Get document by ID."""
        obj = (
            DocumentData.objects.select_related("created_by")
            .prefetch_related("files")
            .filter(id=id)
            .first()
        )
        if obj is None:
            raise DocumentDataNotFoundException()
        return self._to_entity(obj)

    def find_by_name(self, name: str) -> DocumentDataEntity | None:
        """Check whether a document already exists with this name."""
        obj = DocumentData.objects.filter(name=name).first()
        return self._to_entity(obj) if obj else None

    def list_all(self, page: int, page_size: int) -> dict:
        """
        List documents, paginated.

        Returns every (non-deleted) document — there is no tenancy on this
        model. A fork that partitions documents by organization or project
        filters here, from the caller's own assignment rather than from a query
        parameter; see docs/USER_SCOPE.md.
        """
        queryset = (
            DocumentData.objects.select_related("created_by")
            .order_by("-created_at")
            .values(
                "id",
                "name",
                "title",
                "document_type",
                "created_by__id",
                "created_by__username",
                "created_at",
                "updated_at",
            )
        )
        return Paginator.paginate_queryset(queryset, page, page_size)

    def count_all(self) -> int:
        """Total document count."""
        return DocumentData.objects.count()

    def update(self, id: int, entity: UpdateDocumentDataEntity) -> DocumentDataEntity:
        """Update document metadata, writing only the fields that were supplied.

        Same pattern as user_repo.update_user_profile: walk the entity's fields
        and set only the non-None ones, so the generated UPDATE names just the
        columns that changed. The previous version wrote every column from a
        wholesale-rebuilt entity, which blanked anything the request omitted.
        """
        obj = DocumentData.objects.filter(id=id).first()
        if obj is None:
            raise DocumentDataNotFoundException()

        update_fields: list[str] = []
        for field in dataclasses.fields(entity):
            value = getattr(entity, field.name)
            # None means "not supplied". DataclassSerializer guarantees that:
            # it only inserts DRF's `empty` sentinel for partial serializers,
            # and its validated_data property strips the sentinel back out
            # before we ever see it. Pinned by
            # test_partial_body_leaves_unsupplied_fields_none — if that ever
            # fails, a sentinel could be written to the database from here.
            #
            # Consequence worth knowing: a client cannot clear a column back to
            # NULL through this path, because an explicit null and an omitted
            # field are indistinguishable here.
            if value is not None:
                setattr(obj, field.name, value)
                update_fields.append(field.name)

        # An empty body should not issue an UPDATE at all.
        if update_fields:
            obj.updated_at = timezone.now()
            obj.save(update_fields=update_fields + ["updated_at"])

        return self._to_entity(obj)

    def delete(self, id: int) -> None:
        """Soft delete document."""
        DocumentData.objects.filter(id=id).update(is_deleted=True, updated_at=timezone.now())

    def attach_file(self, document_id: int, file_id: int) -> None:
        """Attach file to document (idempotent)."""
        DocumentFile.objects.get_or_create(document_id=document_id, file_id=file_id)

    def remove_file(self, document_id: int, file_id: int) -> None:
        """Remove file from document."""
        DocumentFile.objects.filter(document_id=document_id, file_id=file_id).delete()

    def _to_entity(self, model) -> DocumentDataEntity:
        """Convert model to entity."""
        return DocumentDataEntity(
            id=model.id,
            name=model.name,
            title=model.title,
            description=model.description,
            document_type=model.document_type,
            created_by_id=model.created_by_id,
            created_at=model.created_at.isoformat() if model.created_at else None,
            updated_at=model.updated_at.isoformat() if model.updated_at else None,
        )
