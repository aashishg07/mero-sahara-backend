from rest_framework import serializers
from rest_framework_dataclasses.serializers import DataclassSerializer

from document.domain.entity.document_data_entity import (
    DocumentDataEntity,
    UpdateDocumentDataEntity,
)

DOCUMENT_TYPES = ["general", "report", "image", "archive"]


class CreateDocumentDataSerializer(DataclassSerializer):
    """Create document request — validated data *is* the entity."""

    document_type = serializers.ChoiceField(choices=DOCUMENT_TYPES, default="general")

    class Meta:
        dataclass = DocumentDataEntity
        fields = ["name", "title", "description", "document_type"]
        # `required` is not set here: DataclassSerializer already marks any
        # field with a dataclass default as optional, and `name` (no default)
        # as required. Only allow_blank/allow_null need stating.
        extra_kwargs = {
            "title": {"allow_blank": True},
            "description": {"allow_blank": True},
        }


class UpdateDocumentDataSerializer(DataclassSerializer):
    """Update document request.

    Bound to UpdateDocumentDataEntity rather than DocumentDataEntity: every
    field is optional here, and the strict entity's __post_init__ would reject
    a body that simply omits `name`.
    """

    document_type = serializers.ChoiceField(choices=DOCUMENT_TYPES, required=False)

    class Meta:
        dataclass = UpdateDocumentDataEntity
        fields = ["name", "title", "description", "document_type"]
        # Every field defaults to None on the entity, so all are already
        # optional. An omitted field arrives as None and the repository skips
        # it; see DocumentDataRepository.update.
        extra_kwargs = {
            "title": {"allow_blank": True},
            "description": {"allow_blank": True},
        }


class DocumentDataResponseSerializer(DataclassSerializer):
    """Document response."""

    class Meta:
        dataclass = DocumentDataEntity
        fields = [
            "id",
            "name",
            "title",
            "description",
            "document_type",
            "created_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields
