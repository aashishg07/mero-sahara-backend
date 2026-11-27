from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from activity_log.services.activity_logger import create_log
from common.decorators import require_permission
from common.utils import NUMERIC_PK, APIResponse, Paginator
from document.adapter.serializers.document_data_serializers import (
    CreateDocumentDataSerializer,
    DocumentDataResponseSerializer,
    UpdateDocumentDataSerializer,
)
from document.db.repository.document_data_repo import DocumentDataRepository
from document.db.repository.file_data_repo import FileDataRepository
from document.domain.usecase.document_data_usecase import DocumentDataUseCase


class DocumentDataViewSet(viewsets.ViewSet):
    """Document management endpoints."""

    permission_classes = [IsAuthenticated]
    lookup_value_regex = NUMERIC_PK

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usecase = DocumentDataUseCase(
            DocumentDataRepository(),
            FileDataRepository(),
        )

    @require_permission("document_can_create")
    def create(self, request):
        """Create new document."""
        serializer = CreateDocumentDataSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # 1. ADAPTER: Parse HTTP input ✓
        # 2. DOMAIN: Execute business logic (validated_data IS the entity) ✓
        result = self.usecase.create_document(
            serializer.validated_data, created_by_id=request.user.id
        )

        # 3. AUDIT: Log the action ✓
        # serializer.data, not validated_data: the latter is now a dataclass
        # and create_log expects a dict.
        create_log(
            user=request.user,
            action="create_document",
            current_data=serializer.data,
        )

        # 4. ADAPTER: HTTP response ✓
        return APIResponse.created(DocumentDataResponseSerializer(result).data)

    @require_permission("document_can_view")
    def list(self, request):
        """List documents with pagination."""
        page = Paginator.get_page_number(request)
        page_size = Paginator.get_page_size(request)

        results = self.usecase.list_documents(page, page_size)
        return APIResponse.list(results)

    @require_permission("document_can_view")
    def retrieve(self, request, pk=None):
        """Get document by ID with files."""
        result = self.usecase.get_document(int(pk))
        return APIResponse.retrieve(DocumentDataResponseSerializer(result).data)

    @require_permission("document_can_edit")
    def partial_update(self, request, pk=None):
        """Update document metadata.

        PATCH /api/v1/documents/{id}/. Only `update` (PUT) existed before, so
        PATCH answered 405 on the one resource whose serializer is built for
        partial bodies — every field on UpdateDocumentDataEntity defaults to
        None and the repository skips the omitted ones.
        """
        serializer = UpdateDocumentDataSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # 1. ADAPTER: Parse HTTP input ✓
        # 2. DOMAIN: Execute business logic ✓
        result = self.usecase.update_document(int(pk), serializer.validated_data)

        # 3. AUDIT: Log the action ✓
        create_log(
            user=request.user,
            action="update_document",
            current_data=serializer.data,
        )

        # 4. ADAPTER: HTTP response ✓
        return APIResponse.updated(DocumentDataResponseSerializer(result).data)

    def update(self, request, pk=None):
        """PUT alias for partial_update.

        Kept so the pre-existing PUT route kept working. Both are partial in
        effect: UpdateDocumentDataSerializer has no required fields, and a PUT
        that blanked every omitted column would be a footgun rather than a
        feature — same reasoning as UserViewSet.update.
        """
        return self.partial_update(request, pk=pk)

    @require_permission("document_can_delete")
    def destroy(self, request, pk=None):
        """Soft delete document."""
        self.usecase.delete_document(int(pk))
        create_log(user=request.user, action="delete_document")
        return APIResponse.deleted()

    @action(detail=True, methods=["post"], url_path="files", url_name="attach-file")
    @require_permission("document_can_edit")
    def attach_file(self, request, pk=None):
        """Attach file to document."""
        from document.adapter.serializers.file_data_serializers import AttachFileSerializer

        serializer = AttachFileSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # 1. ADAPTER: Parse HTTP input ✓
        # 2. DOMAIN: Execute business logic ✓
        self.usecase.attach_file_to_document(int(pk), serializer.validated_data["file_id"])

        # 3. AUDIT: Log the action ✓
        create_log(
            user=request.user,
            action="attach_file_to_document",
            current_data=serializer.validated_data,
        )

        # 4. ADAPTER: HTTP response ✓
        return APIResponse.created(
            {"document_id": pk, "file_id": serializer.validated_data["file_id"]}
        )

    @action(
        detail=True,
        methods=["delete"],
        url_path="files/(?P<file_id>[0-9]+)",
        url_name="remove-file",
    )
    @require_permission("document_can_edit")
    def remove_file(self, request, pk=None, file_id=None):
        """Remove file from document."""
        # 1. ADAPTER: Parse URL params ✓
        # 2. DOMAIN: Execute business logic ✓
        self.usecase.remove_file_from_document(int(pk), int(file_id))

        # 3. AUDIT: Log the action ✓
        create_log(
            user=request.user,
            action="remove_file_from_document",
            current_data={"document_id": pk, "file_id": file_id},
        )

        # 4. ADAPTER: HTTP response ✓
        return APIResponse.deleted()
