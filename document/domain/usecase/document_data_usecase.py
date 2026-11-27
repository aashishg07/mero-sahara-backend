from document.domain.entity.document_data_entity import (
    DocumentDataEntity,
    UpdateDocumentDataEntity,
)
from document.domain.error.errors import (
    DocumentDataAlreadyExistsException,
    DocumentDataNotFoundException,
)
from document.domain.ports.document_data_port import DocumentDataRepositoryPort
from document.domain.ports.file_data_port import FileDataRepositoryPort


class DocumentDataUseCase:
    def __init__(
        self,
        document_repo: DocumentDataRepositoryPort,
        file_repo: FileDataRepositoryPort,
    ):
        self.document_repo = document_repo
        self.file_repo = file_repo

    def create_document(self, entity: DocumentDataEntity, created_by_id: int) -> DocumentDataEntity:
        """Create document from an already-validated entity."""
        entity.created_by_id = created_by_id

        existing = self.document_repo.find_by_name(entity.name)
        if existing:
            raise DocumentDataAlreadyExistsException(f"Document '{entity.name}' already exists")
        return self.document_repo.create(entity)

    def get_document(self, document_id: int) -> DocumentDataEntity:
        """Retrieve document by ID."""
        doc = self.document_repo.find_by_id(document_id)
        if not doc:
            raise DocumentDataNotFoundException()
        return doc

    def list_documents(self, page: int, page_size: int) -> dict:
        """List documents, paginated."""
        return self.document_repo.list_all(page, page_size)

    def update_document(
        self, document_id: int, entity: UpdateDocumentDataEntity
    ) -> DocumentDataEntity:
        """Update document metadata.

        Existence check, then straight through: the repo writes only the fields
        that were actually supplied, so there is nothing to merge here.
        """
        self.document_repo.find_by_id(document_id)
        return self.document_repo.update(document_id, entity)

    def delete_document(self, document_id: int) -> None:
        """Soft delete document."""
        self.document_repo.find_by_id(document_id)
        self.document_repo.delete(document_id)

    def attach_file_to_document(self, document_id: int, file_id: int) -> None:
        """Attach file to document."""
        self.document_repo.find_by_id(document_id)
        self.file_repo.find_by_id(file_id)
        self.document_repo.attach_file(document_id, file_id)

    def remove_file_from_document(self, document_id: int, file_id: int) -> None:
        """Remove file from document."""
        self.document_repo.find_by_id(document_id)
        self.file_repo.find_by_id(file_id)
        self.document_repo.remove_file(document_id, file_id)
