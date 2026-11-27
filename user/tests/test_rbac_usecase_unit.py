"""Role, permission and scoped-assignment usecases, with mocked repositories.

Pure domain — no database. Covers the ordering guarantees that matter: a
duplicate is rejected before any write, validation happens before a uniqueness
query, and entity validation raises the exception the exception handler knows
how to render (these used to raise bare ValueError and surface as 500s).
"""

from unittest.mock import Mock

import pytest

from common.exceptions import (
    AlreadyExistsException,
    ObjectNotFoundException,
    ValidationException,
)
from user.domain.entity.permission_entity import UserRoleEntity
from user.domain.usecase.permission_management_usecase import PermissionManagementUseCase
from user.domain.usecase.role_management_usecase import RoleManagementUseCase
from user.domain.usecase.user_role_usecase import UserRoleUseCase


class TestPermissionManagementUseCase:
    def test_invalid_code_raises_validation_not_valueerror(self):
        """PermissionEntity used to raise ValueError here, which no layer caught
        and the exception handler rendered as a bare 500."""
        repo = Mock()

        with pytest.raises(ValidationException):
            PermissionManagementUseCase(repo).create_permission("Not A Code", "desc")

        repo.create_permission.assert_not_called()

    def test_code_is_validated_before_the_existence_query(self):
        repo = Mock()

        with pytest.raises(ValidationException):
            PermissionManagementUseCase(repo).create_permission("BAD CODE", "desc")

        repo.get_permission.assert_not_called()

    def test_duplicate_code_raises_conflict_before_writing(self):
        repo = Mock()
        repo.get_permission.return_value = object()

        with pytest.raises(AlreadyExistsException):
            PermissionManagementUseCase(repo).create_permission("thing_can_do", "desc")

        repo.create_permission.assert_not_called()

    def test_empty_description_is_rejected(self):
        with pytest.raises(ValidationException):
            PermissionManagementUseCase(Mock()).create_permission("thing_can_do", "   ")

    def test_valid_permission_reaches_the_repository(self):
        repo = Mock()
        repo.get_permission.return_value = None

        PermissionManagementUseCase(repo).create_permission("thing_can_do", "desc")

        assert repo.create_permission.call_args.args[0].code == "thing_can_do"


class TestRoleManagementUseCase:
    def test_duplicate_name_raises_conflict_before_writing(self):
        repo = Mock()
        repo.role_name_exists.return_value = True

        with pytest.raises(AlreadyExistsException):
            RoleManagementUseCase(repo).create_role("Editor", "desc")

        repo.create_role.assert_not_called()

    def test_blank_name_raises_validation(self):
        repo = Mock()

        with pytest.raises(ValidationException):
            RoleManagementUseCase(repo).create_role("   ", "desc")

        repo.role_name_exists.assert_not_called()

    def test_valid_role_reaches_the_repository(self):
        repo = Mock()
        repo.role_name_exists.return_value = False

        RoleManagementUseCase(repo).create_role("Editor", "desc")

        assert repo.create_role.call_args.args[0].name == "Editor"

    def test_assign_permissions_to_missing_role_raises_not_found(self):
        repo = Mock()
        repo.get_role_by_id.return_value = None

        with pytest.raises(ObjectNotFoundException):
            RoleManagementUseCase(repo).assign_permissions_to_role(999, ["thing_can_do"])

        repo.assign_permissions_to_role.assert_not_called()


class TestUserRoleUseCase:
    def _entity_args(self):
        return {"user_id": 1, "role_id": 2, "scope_type": "global", "scope_id": None}

    def test_existing_assignment_raises_conflict_before_writing(self):
        repo = Mock()
        repo.exists.return_value = True

        with pytest.raises(AlreadyExistsException):
            UserRoleUseCase(repo).assign_role_to_user(**self._entity_args())

        repo.create.assert_not_called()

    def test_new_assignment_is_persisted(self):
        repo = Mock()
        repo.exists.return_value = False

        UserRoleUseCase(repo).assign_role_to_user(**self._entity_args())

        repo.create.assert_called_once()
        assert repo.create.call_args.args[0].user_id == 1

    def test_existence_is_checked_with_the_full_scope(self):
        """Checking user+role only would wrongly reject the same role at a
        different scope."""
        repo = Mock()
        repo.exists.return_value = False

        UserRoleUseCase(repo).assign_role_to_user(
            user_id=1, role_id=2, scope_type="organization", scope_id=9
        )

        checked = repo.exists.call_args.args[0]
        assert (checked.scope_type, checked.scope_id) == ("organization", 9)


class TestUserRoleEntity:
    """The entity deliberately does not validate the scope pair.

    Its docstring is explicit that whether scope_type/scope_id names a real,
    still-existing entity is a referential question answered by the repository
    at assignment time. Which model scope_id refers to is per-project
    (RBAC_SCOPE_MODELS is a settings dict), so the entity cannot know. These
    tests pin that split so nobody "tightens" the entity and moves the failure
    from a 404 to a confusing 400.
    """

    def test_defaults_to_a_global_assignment(self):
        entity = UserRoleEntity(user_id=1, role_id=2)
        assert (entity.scope_type, entity.scope_id) == ("global", None)

    def test_scope_pair_is_accepted_without_referential_checks(self):
        entity = UserRoleEntity(user_id=1, role_id=2, scope_type="organization", scope_id=999999)
        assert entity.scope_id == 999999

    def test_an_inconsistent_pair_is_left_for_the_repository_to_reject(self):
        """scope_type set with no scope_id constructs fine; the repository then
        fails to resolve the entity and raises ObjectNotFoundException, so the
        assignment fails closed rather than creating a role that reaches
        nothing."""
        entity = UserRoleEntity(user_id=1, role_id=2, scope_type="organization", scope_id=None)
        assert entity.scope_type == "organization"
