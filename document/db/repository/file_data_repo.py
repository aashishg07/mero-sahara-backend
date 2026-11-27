from django.utils import timezone

from common.utils import Paginator
from document.domain.entity.file_data_entity import FileDataEntity
from document.domain.error.errors import FileDataNotFoundException
from document.domain.ports.file_data_port import FileDataRepositoryPort
from document.models import FileData


class FileDataRepository(FileDataRepositoryPort):
    def create(self, entity: FileDataEntity) -> FileDataEntity:
        """Create file record."""
        obj = FileData.objects.create(
            file_name=entity.file_name,
            mime_type=entity.mime_type,
            file_size=entity.file_size,
            storage_path=entity.storage_path,
            file_hash=entity.file_hash,
            uploaded_by_id=entity.uploaded_by_id,
        )
        return self._to_entity(obj)

    def find_by_id(self, id: int) -> FileDataEntity | None:
        """Get file by ID."""
        obj = FileData.objects.filter(id=id).first()
        if obj is None:
            raise FileDataNotFoundException()
        return self._to_entity(obj)

    def find_by_hash(self, file_hash: str) -> FileDataEntity | None:
        """Check if file exists by hash."""
        obj = FileData.objects.filter(file_hash=file_hash).first()
        return self._to_entity(obj) if obj else None

    def list_all(self, page: int, page_size: int) -> dict:
        """List every file, newest first, paginated.

        The soft-delete manager already excludes deleted rows. Ordered
        explicitly because paginating an unordered queryset can repeat or skip
        rows between pages.
        """
        queryset = (
            FileData.objects.order_by("-created_at", "id")
            .select_related("uploaded_by")
            .values(
                "id",
                "file_name",
                "mime_type",
                "file_size",
                "uploaded_by__id",
                "uploaded_by__username",
                "created_at",
                "updated_at",
            )
        )
        return Paginator.paginate_queryset(queryset, page, page_size)

    def list_by_document(self, document_id: int, page: int, page_size: int) -> dict:
        """List files for document, paginated."""
        queryset = (
            FileData.objects.filter(documents__document_id=document_id)
            .select_related("uploaded_by")
            .order_by("documentfile__display_order", "-created_at")
            .values(
                "id",
                "file_name",
                "mime_type",
                "file_size",
                "uploaded_by__id",
                "uploaded_by__username",
                "created_at",
                "updated_at",
            )
        )
        return Paginator.paginate_queryset(queryset, page, page_size)

    def delete(self, id: int) -> None:
        """Soft delete file."""
        FileData.objects.filter(id=id).update(is_deleted=True, updated_at=timezone.now())

    def _to_entity(self, model) -> FileDataEntity:
        """Convert model to entity."""
        return FileDataEntity(
            id=model.id,
            file_name=model.file_name,
            mime_type=model.mime_type,
            file_size=model.file_size,
            storage_path=model.storage_path,
            file_hash=model.file_hash,
            uploaded_by_id=model.uploaded_by_id,
            thumbnail_path=model.thumbnail_path,
            created_at=model.created_at.isoformat() if model.created_at else None,
            updated_at=model.updated_at.isoformat() if model.updated_at else None,
        )
