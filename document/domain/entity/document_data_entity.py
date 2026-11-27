from dataclasses import dataclass

from common.exceptions import ValidationException


@dataclass
class DocumentDataEntity:
    name: str
    title: str | None = None
    description: str | None = None
    document_type: str = "general"
    created_by_id: int | None = None
    id: int | None = None
    # Repo-populated, never user input. The response serializers already
    # declared these output fields against an entity that did not have them.
    created_at: str | None = None
    updated_at: str | None = None

    def __post_init__(self):
        if not self.name or len(self.name.strip()) < 1:
            raise ValidationException("Document name is required")
        if len(self.name) > 255:
            raise ValidationException("Document name max 255 chars")


@dataclass
class UpdateDocumentDataEntity:
    """Partial update payload — every field optional, no validation.

    Deliberately separate from DocumentDataEntity, which validates in
    __post_init__ and would reject a PATCH that simply omits `name`. Same split
    as user.domain.entity.user_entity.UpdateUserProfileEntity.

    A field left as None means "not supplied"; the repository skips it rather
    than writing NULL over the existing value.
    """

    name: str | None = None
    title: str | None = None
    description: str | None = None
    document_type: str | None = None
