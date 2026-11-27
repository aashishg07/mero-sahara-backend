from abc import ABC, abstractmethod

from document.domain.entity.document_data_entity import (
    DocumentDataEntity,
    UpdateDocumentDataEntity,
)


class DocumentDataRepositoryPort(ABC):
    @abstractmethod
    def create(self, entity: DocumentDataEntity) -> DocumentDataEntity:
        """Create new document."""
        pass

    @abstractmethod
    def find_by_id(self, id: int) -> DocumentDataEntity | None:
        """Get document by ID."""
        pass

    @abstractmethod
    def find_by_name(self, name: str) -> DocumentDataEntity | None:
        """Check whether a document already exists with this name."""
        pass

    @abstractmethod
    def list_all(self, page: int, page_size: int) -> dict:
        """List documents with pagination."""
        pass

    @abstractmethod
    def count_all(self) -> int:
        """Total document count."""
        pass

    @abstractmethod
    def update(self, id: int, entity: UpdateDocumentDataEntity) -> DocumentDataEntity:
        """Update document metadata.

        Takes the partial-update entity directly: fields left as None are not
        written, so a PATCH cannot blank a column it never mentioned.
        """
        pass

    @abstractmethod
    def delete(self, id: int) -> None:
        """Soft delete document."""
        pass

    @abstractmethod
    def attach_file(self, document_id: int, file_id: int) -> None:
        """Attach file to document."""
        pass

    @abstractmethod
    def remove_file(self, document_id: int, file_id: int) -> None:
        """Remove file from document."""
        pass
