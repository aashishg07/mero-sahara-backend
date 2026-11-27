import hashlib

from django.conf import settings
from django.core.files.storage import default_storage
from django.db import transaction
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from activity_log.services.activity_logger import create_log
from common.decorators import require_permission
from common.utils import NUMERIC_PK, APIResponse, Paginator
from document.adapter.serializers.file_data_serializers import (
    FileDataResponseSerializer,
    FileUploadSerializer,
)
from document.db.repository.file_data_repo import FileDataRepository
from document.domain.error.errors import FileTooLargeException, InvalidFileTypeException
from document.domain.usecase.file_data_usecase import FileDataUseCase
from document.services.file_type import detect_mime
from document.tasks.thumbnails import process_file_thumbnail


class FileDataViewSet(viewsets.ViewSet):
    """File management endpoints."""

    permission_classes = [IsAuthenticated]
    lookup_value_regex = NUMERIC_PK

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usecase = FileDataUseCase(FileDataRepository())

    @require_permission("document_can_view")
    def list(self, request):
        """List files with pagination.

        GET /api/v1/files/ was previously unmapped — this viewset had create,
        retrieve, destroy and download but no `list`, so the collection route
        answered 405 while every other resource in the project had one.
        """
        return APIResponse.list(
            self.usecase.list_files(
                page=Paginator.get_page_number(request),
                page_size=Paginator.get_page_size(request),
            )
        )

    @require_permission("document_can_create")
    def create(self, request):
        """Upload file and create file record."""
        serializer = FileUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        file_obj = serializer.validated_data["file"]

        # 1. ADAPTER: Parse HTTP input + validate file ✓
        # The only size enforcement in the stack that produces this API's own
        # error shape. nginx caps the body too (NGINX_MAX_BODY_SIZE, kept above
        # this value and checked at boot), but its 413 is an HTML page — that
        # cap exists to reject the absurd before it is buffered to disk, not to
        # express the policy. See config/settings.py and docs/SCALING.md §7.
        max_size = settings.DOCUMENT_MAX_FILE_SIZE
        if file_obj.size > max_size:
            raise FileTooLargeException(f"File exceeds {max_size // (1024 * 1024)}MB limit")

        # Decided from the file's own bytes. The Content-Type header is client
        # input and only gets a say in whether a signature-less file may count
        # as text/plain — see document/services/file_type.py.
        mime_type = detect_mime(file_obj, declared=file_obj.content_type)
        if mime_type not in settings.DOCUMENT_ALLOWED_MIMES:
            # Report the detected type, not the claimed one: echoing an
            # unvalidated client string back into the response is how a header
            # becomes a reflection sink.
            raise InvalidFileTypeException(f"File type {mime_type or 'unrecognised'} not allowed")

        file_hash = self._compute_hash(file_obj)

        # Check for duplicates
        existing = self.usecase.check_duplicate(file_hash)
        if existing:
            create_log(
                user=request.user,
                action="upload_file_duplicate",
                current_data={"file_name": file_obj.name, "hash": file_hash},
            )
            return APIResponse.created(
                FileDataResponseSerializer(existing, context={"request": request}).data
            )

        # 2. DOMAIN: Execute business logic ✓
        # _compute_hash() above already consumed the upload via .chunks(),
        # which leaves the file pointer at EOF — rewind before the storage
        # backend reads it again, or it would persist as an empty file.
        file_obj.seek(0)
        storage_path = default_storage.save(f"documents/{file_hash}/{file_obj.name}", file_obj)
        result = self.usecase.upload_file(
            {
                "file_name": file_obj.name,
                "mime_type": mime_type,
                "file_size": file_obj.size,
                "storage_path": storage_path,
                "file_hash": file_hash,
            },
            uploaded_by_id=request.user.id,
        )

        if mime_type.startswith("image/"):
            transaction.on_commit(lambda: process_file_thumbnail.delay(result.id))

        # 3. AUDIT: Log the action ✓
        create_log(
            user=request.user,
            action="upload_file",
            current_data={"file_name": file_obj.name, "size": file_obj.size},
        )

        # 4. ADAPTER: HTTP response ✓
        return APIResponse.created(
            FileDataResponseSerializer(result, context={"request": request}).data
        )

    @action(detail=True, methods=["get"], url_path="download", url_name="download")
    @require_permission("document_can_view")
    def download_file(self, request, pk=None):
        """Download file."""
        file_data = self.usecase.get_file(int(pk))
        return APIResponse.success({"download_url": default_storage.url(file_data.storage_path)})

    @require_permission("document_can_view")
    def retrieve(self, request, pk=None):
        """Get file metadata."""
        result = self.usecase.get_file(int(pk))
        return APIResponse.retrieve(
            FileDataResponseSerializer(result, context={"request": request}).data
        )

    @require_permission("document_can_delete")
    def destroy(self, request, pk=None):
        """Soft delete file."""
        self.usecase.delete_file(int(pk))
        create_log(user=request.user, action="delete_file")
        return APIResponse.deleted()

    @staticmethod
    def _compute_hash(file_obj) -> str:
        """Compute SHA256 hash of file."""
        sha256_hash = hashlib.sha256()
        for chunk in file_obj.chunks():
            sha256_hash.update(chunk)
        return sha256_hash.hexdigest()
