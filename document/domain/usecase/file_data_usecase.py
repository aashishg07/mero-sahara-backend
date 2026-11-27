from typing import Any

from document.domain.entity.file_data_entity import FileDataEntity
from document.domain.error.errors import FileDataNotFoundException
from document.domain.ports.file_data_port import FileDataRepositoryPort


class FileDataUseCase:
    def __init__(self, file_repo: FileDataRepositoryPort):
        self.file_repo = file_repo

    def upload_file(self, data: dict[str, Any], uploaded_by_id: int) -> FileDataEntity:
        """Create file record from upload data."""
        entity = FileDataEntity(
            file_name=data.get("file_name"),
            mime_type=data.get("mime_type"),
            file_size=data.get("file_size"),
            storage_path=data.get("storage_path"),
            file_hash=data.get("file_hash"),
            uploaded_by_id=uploaded_by_id,
        )
        return self.file_repo.create(entity)

    def get_file(self, file_id: int) -> FileDataEntity:
        """Retrieve file metadata by ID."""
        file = self.file_repo.find_by_id(file_id)
        if not file:
            raise FileDataNotFoundException()
        return file

    def check_duplicate(self, file_hash: str) -> FileDataEntity | None:
        """Check if file exists by hash."""
        return self.file_repo.find_by_hash(file_hash)

    def list_files(self, page: int, page_size: int) -> dict:
        """List every file, paginated."""
        return self.file_repo.list_all(page, page_size)

    def list_document_files(self, document_id: int, page: int, page_size: int) -> dict:
        """List files for document, paginated."""
        return self.file_repo.list_by_document(document_id, page, page_size)

    def delete_file(self, file_id: int) -> None:
        """Soft delete file."""
        self.file_repo.find_by_id(file_id)
        self.file_repo.delete(file_id)
