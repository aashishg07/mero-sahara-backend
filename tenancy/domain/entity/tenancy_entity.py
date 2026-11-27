from dataclasses import dataclass

from common.exceptions import ValidationException


@dataclass
class OrganizationEntity:
    """An organization. `id` is an ordinary AutoField pk — no other identity."""

    name: str
    id: int | None = None
    created_at: str | None = None
    updated_at: str | None = None

    def __post_init__(self):
        if not self.name or not self.name.strip():
            raise ValidationException("name is required")


@dataclass
class ProjectEntity:
    """A project inside one organization."""

    name: str
    organization_id: int
    id: int | None = None
    created_at: str | None = None
    updated_at: str | None = None

    def __post_init__(self):
        if not self.name or not self.name.strip():
            raise ValidationException("name is required")


@dataclass
class TaskEntity:
    """
    A task inside one project. `organization_id` is a denormalized ancestor —
    always derived from the parent project's own organization_id (see
    TaskUseCase.create), never accepted from the caller.
    """

    name: str
    project_id: int
    organization_id: int | None = None
    id: int | None = None
    created_at: str | None = None
    updated_at: str | None = None

    def __post_init__(self):
        if not self.name or not self.name.strip():
            raise ValidationException("name is required")


@dataclass
class OrganizationRoleEntity:
    """A role (Django Group) made available to one organization."""

    organization_id: int
    role_id: int
    role_name: str | None = None
    id: int | None = None
