"""
The concrete, fork-facing example of a scoped domain: Organization -> Project.

OPTIONAL APP — delete it wholesale on a project that has no need for tenancy,
the same way geodata/ is deleted on a non-geospatial project. Nothing in
user/ imports this package: RBAC_SCOPE_MODELS (config/settings.py) is the only
coupling, and it degrades to an empty dict when this app is gone — every
UserRole then has to be scope_type="global" (enforced by the check
constraint), which is a one-line settings edit, not a code change.

Ordinary models, deliberately. Earlier drafts pointed each row's primary key
at a shared `ScopeNode` hierarchy table so authorization and ownership shared
one identity; that bought referential integrity for the scope column at the
cost of a second copy of the organization -> project edge (this file's own
`Project.organization`) that had to be kept in sync with a parallel one. The
current design accepts a weaker guarantee — UserRole.scope_id is a bare int,
resolved against the real table on every check rather than enforced by a
database FK — in exchange for these models needing nothing beyond what an
ordinary Django app would have anyway. See docs/USER_SCOPE.md.

Replace the business fields here with whatever a real project needs — "name"
is a placeholder for an actual organization/project record.
"""

from django.contrib.auth.models import Group
from django.db import models
from django.utils.translation import gettext_lazy as _

from common.utils import DateTimeStamp


class Organization(DateTimeStamp):
    """A root of the scope hierarchy. Ordinary AutoField pk, ordinary row."""

    name = models.CharField(max_length=255, unique=True)

    class Meta:
        db_table = "tenancy_organization"
        ordering = ("name",)
        verbose_name = _("Organization")
        verbose_name_plural = _("Organizations")

    def __str__(self):
        return self.name


class Project(DateTimeStamp):
    """
    A child of exactly one Organization.

    `organization` is this project's only ancestor, so it needs no
    denormalized ancestor column of its own — a leaf one hop from the scope
    types registered in RBAC_SCOPE_MODELS authorizes directly off this FK. A
    fork adding a level below Project (e.g. Assessment) denormalizes
    `organization_id` onto it, copied from `project.organization_id` at create
    time — see user/services/scope_access.py and the plan in local_docs/.
    """

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="projects",
    )
    name = models.CharField(max_length=255)

    class Meta:
        db_table = "tenancy_project"
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "name"], name="uniq_project_name_per_org"
            ),
        ]
        verbose_name = _("Project")
        verbose_name_plural = _("Projects")

    def __str__(self):
        return f"{self.organization.name} / {self.name}"


class Task(DateTimeStamp):
    """
    A child of exactly one Project — the level below the two RBAC_SCOPE_MODELS
    register (organization, project). Deliberately NOT itself registered in
    RBAC_SCOPE_MODELS: nothing is ever assigned a role scoped to "task", so it
    only needs to be *reachable*, never itself an assignment target. See
    docs/USER_SCOPE.md, "Not every scoped model needs to be in
    RBAC_SCOPE_MODELS".

    `organization` is a denormalized ancestor, not a second business
    relationship — it is copied from `project.organization_id` at create time
    (never from client input; see TaskUseCase.create) so that both an
    organization-scoped role and a project-scoped role can reach the same
    task through their own column, with no join. This is the concrete
    instance of the "denormalize every ancestor you need reachability from"
    pattern described in .claude/rules/rbac.md.
    """

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="tasks")
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="tasks")
    name = models.CharField(max_length=255)

    class Meta:
        db_table = "tenancy_task"
        ordering = ("name",)
        # No explicit index on `organization` — Django already indexes every
        # ForeignKey column by default, which is exactly the lookup
        # can_access uses for an organization-scoped role:
        # Task.objects.filter(id=..., organization_id=...).
        verbose_name = _("Task")
        verbose_name_plural = _("Tasks")

    def __str__(self):
        return f"{self.project.name} / {self.name}"


class OrganizationRole(DateTimeStamp):
    """
    Which roles belong to which organization.

    Roles are Django Groups, and Group.name is globally unique — so two
    organizations cannot both own a role literally named "admin". Two things
    follow, and they are easy to confuse:

    - The `{org}_{role}` naming convention exists to satisfy that uniqueness
      and to keep the admin list readable. It is NOT a filter and NOT
      isolation; nothing parses those prefixes.
    - This table is the filter. Listing roles for an organization means joining
      through here, not string-matching names.

    Not a security boundary either: Group rows remain global, so nothing at the
    database level stops a caller assigning another organization's role. The
    assignment path is what must validate the chosen role against the target
    organization's rows here.
    """

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="roles")
    role = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="organization_roles")

    class Meta:
        db_table = "tenancy_organizationrole"
        constraints = [
            models.UniqueConstraint(fields=["organization", "role"], name="uniq_org_role"),
        ]
        verbose_name = _("Organization Role")
        verbose_name_plural = _("Organization Roles")

    def __str__(self):
        return f"{self.organization.name} / {self.role.name}"
