"""
Business logic for the organization/project hierarchy.

Thin by design: the interesting invariant (clearing UserRole rows scoped to a
deleted entity) is enforced transactionally in the repository, because it is a
statement about how two apps' tables are written together — see
user/services/scope_access.py and rules/rbac.md.
"""

from tenancy.domain.entity.tenancy_entity import (
    OrganizationEntity,
    OrganizationRoleEntity,
    ProjectEntity,
    TaskEntity,
)
from tenancy.domain.error.errors import (
    OrganizationNotFoundException,
    OrganizationRoleAlreadyExistsException,
    ProjectNotFoundException,
    TaskNotFoundException,
)
from tenancy.domain.ports.tenancy_port import (
    OrganizationRepositoryPort,
    OrganizationRoleRepositoryPort,
    ProjectRepositoryPort,
    TaskRepositoryPort,
)


class OrganizationUseCase:
    def __init__(self, repository: OrganizationRepositoryPort):
        self.repo = repository

    def lookup(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
        organization_id: int | None = None,
    ) -> dict:
        """Lean {id, label} page of organizations, for pickers."""
        return self.repo.lookup(
            search=search, page=page, page_size=page_size, organization_id=organization_id
        )

    def create(self, name: str) -> OrganizationEntity:
        return self.repo.create(OrganizationEntity(name=name))

    def get(self, organization_id: int) -> OrganizationEntity:
        organization = self.repo.get(organization_id)
        if organization is None:
            raise OrganizationNotFoundException(f"Organization {organization_id} not found")
        return organization

    def list(self, page: int = 1, page_size: int = 10, organization_id: int | None = None) -> dict:
        """
        organization_id: restrict to exactly one organization. Set by the
        adapter from the caller's own UserRole (see tenancy_viewsets.py's
        _list_restriction), never taken from an unvalidated client value.
        """
        return self.repo.list(page, page_size, organization_id)

    def update(self, organization_id: int, name: str) -> OrganizationEntity:
        return self.repo.update(organization_id, name)

    def delete(self, organization_id: int) -> bool:
        """
        Deletes the organization AND every project under it (DB CASCADE), plus
        any UserRole scoped to the organization or one of its projects.
        """
        return self.repo.delete(organization_id)


class ProjectUseCase:
    def __init__(self, repository: ProjectRepositoryPort):
        self.repo = repository

    def lookup(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
        organization_id: int | None = None,
        project_id: int | None = None,
    ) -> dict:
        """Lean {id, label} page of projects, for pickers."""
        return self.repo.lookup(
            search=search,
            page=page,
            page_size=page_size,
            organization_id=organization_id,
            project_id=project_id,
        )

    def create(self, name: str, organization_id: int) -> ProjectEntity:
        return self.repo.create(ProjectEntity(name=name, organization_id=organization_id))

    def get(self, project_id: int) -> ProjectEntity:
        project = self.repo.get(project_id)
        if project is None:
            raise ProjectNotFoundException(f"Project {project_id} not found")
        return project

    def list(
        self,
        organization_id: int | None = None,
        project_id: int | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict:
        """
        Both filters are set by the adapter from the caller's own UserRole
        (or, for organization_id, a client narrowing validated against it)
        — never taken from an unvalidated client value on their own. See
        tenancy_viewsets.py's _list_restriction.
        """
        return self.repo.list(organization_id, project_id, page, page_size)

    def update(self, project_id: int, name: str) -> ProjectEntity:
        return self.repo.update(project_id, name)

    def delete(self, project_id: int) -> bool:
        return self.repo.delete(project_id)


class TaskUseCase:
    def __init__(self, repository: TaskRepositoryPort):
        self.repo = repository

    def create(self, name: str, project_id: int) -> TaskEntity:
        """
        organization_id is not accepted here — only project_id. The
        repository derives organization_id from the parent project's own
        organization_id at write time, the "compulsory derivation from the
        immediate parent" rule in .claude/rules/rbac.md — never from the
        caller, so a task can never claim an organization its project does
        not belong to.
        """
        return self.repo.create(TaskEntity(name=name, project_id=project_id))

    def get(self, task_id: int) -> TaskEntity:
        task = self.repo.get(task_id)
        if task is None:
            raise TaskNotFoundException(f"Task {task_id} not found")
        return task

    def list_for_project(self, project_id: int, page: int = 1, page_size: int = 10) -> dict:
        return self.repo.list_for_project(project_id, page, page_size)

    def delete(self, task_id: int) -> bool:
        return self.repo.delete(task_id)


class OrganizationRoleUseCase:
    def __init__(self, repository: OrganizationRoleRepositoryPort):
        self.repo = repository

    def add(self, organization_id: int, role_id: int) -> OrganizationRoleEntity:
        if self.repo.belongs_to_organization(organization_id, role_id):
            raise OrganizationRoleAlreadyExistsException()
        return self.repo.add(organization_id, role_id)

    def remove(self, organization_id: int, role_id: int) -> bool:
        return self.repo.remove(organization_id, role_id)

    def list_for_organization(self, organization_id: int) -> list[OrganizationRoleEntity]:
        """
        The roles this organization may assign.

        This is the filter that replaces guessing from `{org}_{role}` name
        prefixes — nothing parses names.
        """
        return self.repo.list_for_organization(organization_id)

    def belongs_to_organization(self, organization_id: int, role_id: int) -> bool:
        """
        Guard for the assignment path: Group rows are global, so without this
        one organization could assign another's role.
        """
        return self.repo.belongs_to_organization(organization_id, role_id)
