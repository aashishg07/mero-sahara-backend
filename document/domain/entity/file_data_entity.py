from dataclasses import dataclass

from common.exceptions import ValidationException


@dataclass
class FileDataEntity:
    file_name: str
    mime_type: str
    file_size: int
    storage_path: str
    file_hash: str | None = None
    uploaded_by_id: int | None = None
    id: int | None = None
    # Repo-populated, never user input. thumbnail_path is set later by the
    # async thumbnail task (see document/tasks/thumbnails.py), not at upload
    # time — None until that task completes for image uploads.
    thumbnail_path: str | None = None
    created_at: str | None = None
    updated_at: str | None = None

    def __post_init__(self):
        if not self.file_name or len(self.file_name.strip()) < 1:
            raise ValidationException("File name is required")
        if len(self.file_name) > 255:
            raise ValidationException("File name max 255 chars")
        if self.file_size <= 0:
            raise ValidationException("File size must be greater than 0")
        if not self.mime_type or len(self.mime_type.strip()) < 1:
            raise ValidationException("MIME type is required")
        if not self.storage_path or len(self.storage_path.strip()) < 1:
            raise ValidationException("Storage path is required")
