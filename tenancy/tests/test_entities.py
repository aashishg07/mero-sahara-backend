"""Tenancy entity invariants.

The scope-isolation suites exercised these entities indirectly through HTTP.
These pin the rules directly, in particular Task's denormalized ancestor: it is
derived from the parent project, never accepted from the caller, and that is
what stops a caller placing a task under an organization it cannot reach.
"""

import pytest

from common.exceptions import ValidationException
from tenancy.domain.entity.tenancy_entity import (
    OrganizationEntity,
    OrganizationRoleEntity,
    ProjectEntity,
    TaskEntity,
)


class TestOrganizationEntity:
    @pytest.mark.parametrize("name", ["", "   ", None])
    def test_blank_name_is_rejected(self, name):
        with pytest.raises(ValidationException):
            OrganizationEntity(name=name)

    def test_valid_name_is_accepted(self):
        assert OrganizationEntity(name="Acme").name == "Acme"

    def test_id_is_optional_before_persistence(self):
        assert OrganizationEntity(name="Acme").id is None


class TestProjectEntity:
    @pytest.mark.parametrize("name", ["", "   ", None])
    def test_blank_name_is_rejected(self, name):
        with pytest.raises(ValidationException):
            ProjectEntity(name=name, organization_id=1)

    def test_organization_is_required_positionally(self):
        """A project without an organization has no scope to be reached from."""
        with pytest.raises(TypeError):
            ProjectEntity(name="Apollo")

    def test_valid_project_is_accepted(self):
        entity = ProjectEntity(name="Apollo", organization_id=3)
        assert (entity.name, entity.organization_id) == ("Apollo", 3)


class TestTaskEntity:
    @pytest.mark.parametrize("name", ["", "   ", None])
    def test_blank_name_is_rejected(self, name):
        with pytest.raises(ValidationException):
            TaskEntity(name=name, project_id=1)

    def test_project_is_required(self):
        with pytest.raises(TypeError):
            TaskEntity(name="Ship it")

    def test_organization_id_defaults_to_none_not_a_caller_value(self):
        """organization_id is a denormalized ancestor filled in by TaskUseCase
        from the parent project. Defaulting to None means forgetting to derive
        it makes the task unreachable by an org-scoped role — failing closed —
        rather than silently trusting whatever the caller sent."""
        assert TaskEntity(name="Ship it", project_id=1).organization_id is None


class TestOrganizationRoleEntity:
    def test_carries_the_role_name_for_display(self):
        entity = OrganizationRoleEntity(organization_id=1, role_id=2, role_name="admin")
        assert entity.role_name == "admin"
