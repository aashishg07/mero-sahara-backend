"""
Persistence for the organization/project hierarchy.

Ordinary Django ORM — no second identity table to keep in step with these
rows. The one non-obvious duty each delete() carries: UserRole.scope_id is a
bare int with no database FK to either model here (see
user/services/scope_access.py for why), so deleting an Organization or
Project does NOT cascade to the UserRole rows pointing at it. Each delete()
below clears them explicitly, in the same transaction, so a role never
survives its scope.
"""

from django.contrib.auth.models import Group
from django.db import transaction

from common.exceptions import ObjectNotFoundException
from common.utils import Paginator
from common.utils.lookup import lookup_page
from tenancy.domain.entity.tenancy_entity import (
    OrganizationEntity,
    OrganizationRoleEntity,
    ProjectEntity,
    TaskEntity,
)
from tenancy.domain.error.errors import (
    OrganizationNotFoundException,
    ProjectNotFoundException,
)
from tenancy.domain.ports.tenancy_port import (
    OrganizationRepositoryPort,
    OrganizationRoleRepositoryPort,
    ProjectRepositoryPort,
    TaskRepositoryPort,
)
from tenancy.models import Organization, OrganizationRole, Project, Task


class OrganizationRepository(OrganizationRepositoryPort):
    def create(self, entity: OrganizationEntity) -> OrganizationEntity:
        organization = Organization.objects.create(name=entity.name)
        return self._to_entity(organization)

    def get(self, organization_id: int) -> OrganizationEntity | None:
        organization = Organization.objects.filter(pk=organization_id).first()
        return self._to_entity(organization) if organization else None

    def lookup(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
        organization_id: int | None = None,
    ) -> dict:
        """Lean {id, label} page of organizations.

        organization_id is the caller's own restriction resolved from their
        UserRole, never anything the client sent — same contract as list().
        """
        queryset = Organization.objects.all()
        if organization_id is not None:
            queryset = queryset.filter(pk=organization_id)
        return lookup_page(
            queryset,
            label="name",
            page=page,
            page_size=page_size,
            search=search,
            search_fields=("name",),
        )

    def list(self, page: int = 1, page_size: int = 10, organization_id: int | None = None) -> dict:
        queryset = Organization.objects.all()
        if organization_id is not None:
            queryset = queryset.filter(pk=organization_id)
        queryset = queryset.values("id", "name", "created_at", "updated_at")
        paginated = Paginator.paginate_queryset(queryset, page, page_size)
        paginated["results"] = [
            {
                "id": row["id"],
                "name": row["name"],
                "created_at": row["created_at"].isoformat() if row["created_at"] else None,
                "updated_at": row["updated_at"].isoformat() if row["updated_at"] else None,
            }
            for row in paginated["results"]
        ]
        return paginated

    def update(self, organization_id: int, name: str) -> OrganizationEntity:
        organization = Organization.objects.filter(pk=organization_id).first()
        if organization is None:
            raise OrganizationNotFoundException(f"Organization {organization_id} not found")

        organization.name = name
        organization.save(update_fields=["name", "updated_at"])
        return self._to_entity(organization)

    @transaction.atomic
    def delete(self, organization_id: int) -> bool:
        """
        Delete the organization (DB CASCADE removes its Project rows), then
        clear any UserRole pointing at the organization itself or at one of
        those projects. Project ids are captured before the CASCADE deletes
        them.
        """
        from user.models import UserRole

        project_ids = list(
            Project.objects.filter(organization_id=organization_id).values_list("id", flat=True)
        )

        deleted_count, _ = Organization.objects.filter(pk=organization_id).delete()
        if not deleted_count:
            return False

        UserRole.objects.filter(scope_type="organization", scope_id=organization_id).delete()
        if project_ids:
            UserRole.objects.filter(scope_type="project", scope_id__in=project_ids).delete()
        return True

    def _to_entity(self, model: Organization) -> OrganizationEntity:
        return OrganizationEntity(
            id=model.pk,
            name=model.name,
            created_at=model.created_at.isoformat() if model.created_at else None,
            updated_at=model.updated_at.isoformat() if model.updated_at else None,
        )


class ProjectRepository(ProjectRepositoryPort):
    def create(self, entity: ProjectEntity) -> ProjectEntity:
        organization = Organization.objects.filter(pk=entity.organization_id).first()
        if organization is None:
            raise OrganizationNotFoundException(f"Organization {entity.organization_id} not found")

        project = Project.objects.create(organization=organization, name=entity.name)
        return self._to_entity(project)

    def get(self, project_id: int) -> ProjectEntity | None:
        project = Project.objects.filter(pk=project_id).first()
        return self._to_entity(project) if project else None

    def lookup(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
        organization_id: int | None = None,
        project_id: int | None = None,
    ) -> dict:
        """Lean {id, label} page of projects.

        The organization_id / project_id narrowing comes from the caller's own
        UserRole via list_scope, exactly as list() does. Skipping it would make
        this endpoint hand every tenant's project names to any caller holding
        project_can_view — see docs/USER_SCOPE.md.
        """
        queryset = Project.objects.all()
        if project_id is not None:
            queryset = queryset.filter(pk=project_id)
        elif organization_id is not None:
            queryset = queryset.filter(organization_id=organization_id)
        return lookup_page(
            queryset,
            label="name",
            page=page,
            page_size=page_size,
            search=search,
            search_fields=("name",),
        )

    def list(
        self,
        organization_id: int | None = None,
        project_id: int | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict:
        queryset = Project.objects.all()
        if project_id is not None:
            queryset = queryset.filter(pk=project_id)
        elif organization_id is not None:
            queryset = queryset.filter(organization_id=organization_id)

        queryset = queryset.values("id", "organization_id", "name", "created_at", "updated_at")
        paginated = Paginator.paginate_queryset(queryset, page, page_size)
        paginated["results"] = [
            {
                "id": row["id"],
                "organization_id": row["organization_id"],
                "name": row["name"],
                "created_at": row["created_at"].isoformat() if row["created_at"] else None,
                "updated_at": row["updated_at"].isoformat() if row["updated_at"] else None,
            }
            for row in paginated["results"]
        ]
        return paginated

    def update(self, project_id: int, name: str) -> ProjectEntity:
        project = Project.objects.filter(pk=project_id).first()
        if project is None:
            raise ProjectNotFoundException(f"Project {project_id} not found")

        project.name = name
        project.save(update_fields=["name", "updated_at"])
        return self._to_entity(project)

    @transaction.atomic
    def delete(self, project_id: int) -> bool:
        """Delete the project and clear any UserRole scoped to it — see
        OrganizationRepository.delete for why this isn't a DB cascade."""
        from user.models import UserRole

        deleted_count, _ = Project.objects.filter(pk=project_id).delete()
        if not deleted_count:
            return False

        UserRole.objects.filter(scope_type="project", scope_id=project_id).delete()
        return True

    def _to_entity(self, model: Project) -> ProjectEntity:
        return ProjectEntity(
            id=model.pk,
            organization_id=model.organization_id,
            name=model.name,
            created_at=model.created_at.isoformat() if model.created_at else None,
            updated_at=model.updated_at.isoformat() if model.updated_at else None,
        )


class TaskRepository(TaskRepositoryPort):
    def create(self, entity: TaskEntity) -> TaskEntity:
        project = Project.objects.filter(pk=entity.project_id).first()
        if project is None:
            raise ProjectNotFoundException(f"Project {entity.project_id} not found")

        task = Task.objects.create(
            project=project,
            organization_id=project.organization_id,  # derived, never from the caller
            name=entity.name,
        )
        return self._to_entity(task)

    def get(self, task_id: int) -> TaskEntity | None:
        task = Task.objects.filter(pk=task_id).first()
        return self._to_entity(task) if task else None

    def list_for_project(self, project_id: int, page: int = 1, page_size: int = 10) -> dict:
        queryset = Task.objects.filter(project_id=project_id).values(
            "id", "project_id", "organization_id", "name", "created_at", "updated_at"
        )
        paginated = Paginator.paginate_queryset(queryset, page, page_size)
        paginated["results"] = [
            {
                "id": row["id"],
                "project_id": row["project_id"],
                "organization_id": row["organization_id"],
                "name": row["name"],
                "created_at": row["created_at"].isoformat() if row["created_at"] else None,
                "updated_at": row["updated_at"].isoformat() if row["updated_at"] else None,
            }
            for row in paginated["results"]
        ]
        return paginated

    def delete(self, task_id: int) -> bool:
        deleted_count, _ = Task.objects.filter(pk=task_id).delete()
        return deleted_count > 0

    def _to_entity(self, model: Task) -> TaskEntity:
        return TaskEntity(
            id=model.pk,
            project_id=model.project_id,
            organization_id=model.organization_id,
            name=model.name,
            created_at=model.created_at.isoformat() if model.created_at else None,
            updated_at=model.updated_at.isoformat() if model.updated_at else None,
        )


class OrganizationRoleRepository(OrganizationRoleRepositoryPort):
    def add(self, organization_id: int, role_id: int) -> OrganizationRoleEntity:
        organization = Organization.objects.filter(pk=organization_id).first()
        if organization is None:
            raise OrganizationNotFoundException(f"Organization {organization_id} not found")

        role = Group.objects.filter(id=role_id).first()
        if role is None:
            raise ObjectNotFoundException(f"Role {role_id} not found")

        link, _ = OrganizationRole.objects.get_or_create(organization=organization, role=role)
        # On the "get" branch get_or_create returns a freshly loaded row with an
        # empty FK cache, so _to_entity's model.role.name would issue another
        # SELECT for a Group already in hand. (list_for_organization avoids this
        # with select_related; this path just missed it.)
        link.role = role
        return self._to_entity(link)

    def remove(self, organization_id: int, role_id: int) -> bool:
        deleted_count, _ = OrganizationRole.objects.filter(
            organization_id=organization_id, role_id=role_id
        ).delete()
        return deleted_count > 0

    def list_for_organization(self, organization_id: int) -> list[OrganizationRoleEntity]:
        links = OrganizationRole.objects.select_related("role").filter(
            organization_id=organization_id
        )
        return [self._to_entity(link) for link in links]

    def belongs_to_organization(self, organization_id: int, role_id: int) -> bool:
        return OrganizationRole.objects.filter(
            organization_id=organization_id, role_id=role_id
        ).exists()

    def _to_entity(self, model: OrganizationRole) -> OrganizationRoleEntity:
        return OrganizationRoleEntity(
            id=model.id,
            organization_id=model.organization_id,
            role_id=model.role_id,
            role_name=model.role.name,
        )
