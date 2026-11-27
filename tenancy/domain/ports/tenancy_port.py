"""
Ports for the organization/project hierarchy and its per-organization roles.
"""

from abc import ABC, abstractmethod

from tenancy.domain.entity.tenancy_entity import (
    OrganizationEntity,
    OrganizationRoleEntity,
    ProjectEntity,
    TaskEntity,
)


class OrganizationRepositoryPort(ABC):
    @abstractmethod
    def lookup(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
        organization_id: int | None = None,
    ) -> dict:
        """Lean {id, label} page of organizations, scoped by the caller's own role."""
        pass

    @abstractmethod
    def create(self, entity: OrganizationEntity) -> OrganizationEntity:
        pass

    @abstractmethod
    def get(self, organization_id: int) -> OrganizationEntity | None:
        pass

    @abstractmethod
    def list(self, page: int = 1, page_size: int = 10, organization_id: int | None = None) -> dict:
        pass

    @abstractmethod
    def update(self, organization_id: int, name: str) -> OrganizationEntity:
        pass

    @abstractmethod
    def delete(self, organization_id: int) -> bool:
        """
        Delete the organization and everything beneath it.

        Implementations must also clear any UserRole scoped to this
        organization or to a project underneath it — there is no database FK
        from UserRole.scope_id to do that automatically (see
        user/services/scope_access.py), so this is the one place a stale
        scope_id can otherwise be left behind.
        """
        pass


class ProjectRepositoryPort(ABC):
    @abstractmethod
    def lookup(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
        organization_id: int | None = None,
        project_id: int | None = None,
    ) -> dict:
        """Lean {id, label} page of projects, scoped by the caller's own role."""
        pass

    @abstractmethod
    def create(self, entity: ProjectEntity) -> ProjectEntity:
        pass

    @abstractmethod
    def get(self, project_id: int) -> ProjectEntity | None:
        pass

    @abstractmethod
    def list(
        self,
        organization_id: int | None = None,
        project_id: int | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict:
        pass

    @abstractmethod
    def update(self, project_id: int, name: str) -> ProjectEntity:
        pass

    @abstractmethod
    def delete(self, project_id: int) -> bool:
        """Delete the project. Implementations must also clear any UserRole
        scoped to it — see OrganizationRepositoryPort.delete."""
        pass


class TaskRepositoryPort(ABC):
    @abstractmethod
    def create(self, entity: TaskEntity) -> TaskEntity:
        """Create a task under a project. Implementations derive organization_id
        from the parent project — see the TaskEntity/TaskUseCase docstrings."""
        pass

    @abstractmethod
    def get(self, task_id: int) -> TaskEntity | None:
        pass

    @abstractmethod
    def list_for_project(self, project_id: int, page: int = 1, page_size: int = 10) -> dict:
        pass

    @abstractmethod
    def delete(self, task_id: int) -> bool:
        pass


class OrganizationRoleRepositoryPort(ABC):
    @abstractmethod
    def add(self, organization_id: int, role_id: int) -> OrganizationRoleEntity:
        pass

    @abstractmethod
    def remove(self, organization_id: int, role_id: int) -> bool:
        pass

    @abstractmethod
    def list_for_organization(self, organization_id: int) -> list[OrganizationRoleEntity]:
        """The roles this organization may assign — the per-org role filter."""
        pass

    @abstractmethod
    def belongs_to_organization(self, organization_id: int, role_id: int) -> bool:
        """
        Whether this role is one of the organization's own.

        Group rows are global, so this is the check that stops one
        organization assigning another's role.
        """
        pass
