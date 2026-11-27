from django.contrib.auth.models import User
from django.db import models

from common.managers import SoftDeleteManager
from common.utils import DateTimeStamp


class DocumentData(DateTimeStamp):
    """
    Document metadata container.

    Deliberately unscoped — an ordinary app model with no tenancy of its own.

    This model used to carry its own `scope_type` + `scope_id` pair, a second
    scoping vocabulary that predated and never connected to RBAC's. It was
    filtered from query parameters, so it narrowed a list without isolating
    anything: any caller could ask for another scope's documents and receive
    them. Keeping a half-boundary that looks like a real one is worse than
    having none, so it is gone.

    A project that needs documents partitioned by organization or project adds
    that here deliberately — a real FK to the owning entity (e.g.
    `tenancy.Organization`), filtered from the caller's own `UserRole` rather
    than from a query parameter. See docs/USER_SCOPE.md for how that
    filtering layer should be built.
    """

    DOCUMENT_TYPES = [
        ("general", "General"),
        ("report", "Report"),
        ("image", "Image"),
        ("archive", "Archive"),
    ]

    name = models.CharField(max_length=255, db_index=True)
    title = models.CharField(max_length=255, blank=True, null=True)
    description = models.TextField(blank=True, null=True)
    document_type = models.CharField(max_length=50, choices=DOCUMENT_TYPES, default="general")

    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="documents")

    is_deleted = models.BooleanField(default=False, db_index=True)
    objects = SoftDeleteManager()

    class Meta:
        db_table = "document_documentdata"
        indexes = [
            models.Index(fields=["created_by"], name="idx_doc_created_by"),
            models.Index(fields=["-created_at"], name="idx_doc_created_at"),
            models.Index(fields=["document_type"], name="idx_doc_type"),
        ]
        constraints = [
            # Names are now unique across the whole table rather than per
            # scope. That is the direct consequence of dropping scoping: with
            # no scope there is nothing left to disambiguate two documents
            # called "Budget". A fork that reintroduces scoping should widen
            # this constraint to include its scope column again.
            models.UniqueConstraint(
                fields=["name"],
                name="unique_doc_name",
                condition=models.Q(is_deleted=False),
            ),
        ]

    def __str__(self):
        return self.name


class FileData(DateTimeStamp):
    """File metadata + storage reference."""

    file_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=100)
    file_size = models.BigIntegerField()
    storage_path = models.CharField(max_length=512)
    file_hash = models.CharField(max_length=64, blank=True, null=True)
    thumbnail_path = models.CharField(max_length=512, blank=True, null=True)

    uploaded_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name="uploaded_files",
    )

    is_deleted = models.BooleanField(default=False, db_index=True)
    objects = SoftDeleteManager()

    class Meta:
        db_table = "document_filedata"
        indexes = [
            models.Index(fields=["file_name"], name="idx_file_name"),
            models.Index(fields=["-created_at"], name="idx_file_created_at"),
            models.Index(fields=["mime_type"], name="idx_file_mime"),
            models.Index(fields=["file_hash"], name="idx_file_hash"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["file_hash", "storage_path"],
                name="unique_file_storage",
                condition=models.Q(is_deleted=False),
            ),
        ]

    def __str__(self):
        return self.file_name


class DocumentFile(models.Model):
    """N:M relation: document → files."""

    document = models.ForeignKey(DocumentData, on_delete=models.CASCADE, related_name="files")
    file = models.ForeignKey(FileData, on_delete=models.PROTECT, related_name="documents")
    display_order = models.IntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "document_documentfile"
        unique_together = ("document", "file")
        indexes = [
            models.Index(fields=["document", "display_order"], name="idx_doc_file_order"),
        ]

    def __str__(self):
        return f"{self.document.name} -> {self.file.file_name}"
