from abc import ABC, abstractmethod

from document.domain.entity.file_data_entity import FileDataEntity


class FileDataRepositoryPort(ABC):
    @abstractmethod
    def create(self, entity: FileDataEntity) -> FileDataEntity:
        """Create new file record."""
        pass

    @abstractmethod
    def find_by_id(self, id: int) -> FileDataEntity | None:
        """Get file by ID."""
        pass

    @abstractmethod
    def find_by_hash(self, file_hash: str) -> FileDataEntity | None:
        """Check if file exists by hash (prevent duplicates)."""
        pass

    @abstractmethod
    def list_all(self, page: int, page_size: int) -> dict:
        """List every file with pagination."""
        pass

    @abstractmethod
    def list_by_document(self, document_id: int, page: int, page_size: int) -> dict:
        """List files for document with pagination."""
        pass

    @abstractmethod
    def delete(self, id: int) -> None:
        """Soft delete file."""
        pass
