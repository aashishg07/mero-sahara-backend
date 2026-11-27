from django.core.files.storage import default_storage
from rest_framework import serializers
from rest_framework_dataclasses.serializers import DataclassSerializer

from common.utils import absolute_storage_url
from document.domain.entity.file_data_entity import FileDataEntity


class AttachFileSerializer(serializers.Serializer):
    """Attach file to document request.

    Plain Serializer on purpose: an action payload with no entity behind it,
    matching the precedent in user/ (AssignRoleSerializer, UserRoleRemoveSerializer).
    """

    file_id = serializers.IntegerField()


class FileDataResponseSerializer(DataclassSerializer):
    """
    File response. storage_path is deliberately never exposed (internal-only,
    used server-side to build the download/thumbnail URLs) — thumbnail_url is
    the derived, request-relative form a client actually needs, mirroring how
    siteinfo exposes app_logo_url instead of a raw storage path.
    """

    thumbnail_url = serializers.SerializerMethodField()

    class Meta:
        dataclass = FileDataEntity
        fields = [
            "id",
            "file_name",
            "mime_type",
            "file_size",
            "uploaded_by_id",
            "thumbnail_url",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "file_name",
            "mime_type",
            "file_size",
            "uploaded_by_id",
            "created_at",
            "updated_at",
        ]

    def get_thumbnail_url(self, obj) -> str | None:
        if not obj.thumbnail_path:
            return None
        url = default_storage.url(obj.thumbnail_path)
        request = self.context.get("request")
        return absolute_storage_url(url, request) if request else url


class FileUploadSerializer(serializers.Serializer):
    """File upload request — action payload, no entity backing."""

    file = serializers.FileField()
