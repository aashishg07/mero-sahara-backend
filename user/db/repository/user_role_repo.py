"""
UserRole Repository
Django implementation for scoped user role management with entity conversion
"""

from django.contrib.auth.models import Group, User
from django.db import transaction

from common.exceptions import ObjectNotFoundException
from user.domain.entity.permission_entity import UserRoleEntity
from user.domain.ports.user_role_port import UserRoleRepositoryPort
from user.models import UserRole
from user.services.scope_access import scope_model


class UserRoleRepository(UserRoleRepositoryPort):
    """
    Persistence for the /api/v1/user-roles/ endpoints.

    Every write here also syncs user.groups to the assigned role, for the same
    reason PermissionRepository.assign_role_to_user does: Django's has_perm()
    never reads this table, so leaving the two out of step would mean an
    assignment that shows in the UI but grants nothing (or worse, a removed
    assignment that still grants). See rules/rbac.md.
    """

    @staticmethod
    def _sync_groups(user: User, group: Group | None) -> None:
        """Point user.groups at exactly `group`, or clear it when None."""
        user.groups.set([group] if group is not None else [])
        for attr in ("_perm_cache", "_user_perm_cache", "_group_perm_cache"):
            if hasattr(user, attr):
                delattr(user, attr)

    def exists(self, entity: UserRoleEntity) -> bool:
        """
        Whether this user already holds this exact role at this exact scope.

        Note a user may hold only one role at all (user is a OneToOneField),
        so a True here means "no change needed" while a False may still mean
        "replace the role they currently have".
        """
        return UserRole.objects.filter(
            user_id=entity.user_id,
            role_id=entity.role_id,
            scope_type=entity.scope_type,
            scope_id=entity.scope_id,
        ).exists()

    @transaction.atomic
    def create(self, entity: UserRoleEntity) -> UserRoleEntity:
        """
        Assign the user's role, replacing whatever they held before.

        update_or_create rather than create: user is a OneToOneField, so a
        second assignment is a replacement, not an error.

        ORM exceptions are translated to domain exceptions here so the use case
        layer never needs to import Django (rules/exceptions.md).

        Raises:
            ObjectNotFoundException: If the user, role, or scope entity does
                not exist
        """
        try:
            user = User.objects.get(id=entity.user_id)
        except User.DoesNotExist:
            raise ObjectNotFoundException(f"User with id {entity.user_id} not found")

        try:
            role = Group.objects.get(id=entity.role_id)
        except Group.DoesNotExist:
            raise ObjectNotFoundException(f"Role with id {entity.role_id} not found")

        scope_id = entity.scope_id
        if entity.scope_type == UserRole.SCOPE_GLOBAL:
            scope_id = None
        else:
            model = scope_model(entity.scope_type)
            if model is None:
                raise ObjectNotFoundException(f"Unknown scope_type {entity.scope_type!r}")
            if scope_id is None or not model.objects.filter(id=scope_id).exists():
                raise ObjectNotFoundException(f"{entity.scope_type} with id {scope_id} not found")

        user_role, _ = UserRole.objects.update_or_create(
            user=user,
            defaults={"role": role, "scope_type": entity.scope_type, "scope_id": scope_id},
        )
        self._sync_groups(user, role)

        return self._to_entity(user_role)

    def find_by_user_and_scope(
        self, user_id: int, scope_type: str, scope_id: int | None
    ) -> list[UserRoleEntity]:
        """
        The user's role at this exact scope, as a list for API-shape stability.

        Exact match only — this answers "what is assigned here", not "what may
        act here". Whether it also reaches this scope through
        user.services.scope_access.can_access is the permission check's
        business.
        """
        user_roles = UserRole.objects.select_related("role").filter(
            user_id=user_id, scope_type=scope_type, scope_id=scope_id
        )

        return [self._to_entity(ur) for ur in user_roles]

    @transaction.atomic
    def delete(self, user_id: int, role_id: int, scope_type: str, scope_id: int | None) -> bool:
        """Remove the assignment and clear the user's group membership with it."""
        deleted_count, _ = UserRole.objects.filter(
            user_id=user_id, role_id=role_id, scope_type=scope_type, scope_id=scope_id
        ).delete()

        if deleted_count:
            user = User.objects.filter(id=user_id).first()
            if user is not None:
                self._sync_groups(user, None)

        return deleted_count > 0

    def get_scope_users_with_roles(
        self, scope_type: str, scope_id: int | None
    ) -> list[UserRoleEntity]:
        """Everyone assigned directly at this scope."""
        user_roles = UserRole.objects.select_related("user", "role").filter(
            scope_type=scope_type, scope_id=scope_id
        )

        return [self._to_entity(ur) for ur in user_roles]

    def _to_entity(self, model: UserRole) -> UserRoleEntity:
        """
        Convert Django model to domain entity.

        Args:
            model: UserRole model instance

        Returns:
            UserRoleEntity: Domain entity
        """
        return UserRoleEntity(
            id=model.id,
            user_id=model.user_id,
            role_id=model.role_id,
            scope_type=model.scope_type,
            scope_id=model.scope_id,
            created_at=model.created_at.isoformat() if model.created_at else None,
            updated_at=model.updated_at.isoformat() if model.updated_at else None,
        )
