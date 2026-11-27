"""
Permission Repository
Django implementation for permission checking and role management
"""

from django.contrib.auth.models import Group, Permission, User
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Q

from common.exceptions import ObjectNotFoundException, ValidationException
from common.utils import Paginator
from common.utils.lookup import lookup_page
from user.domain.entity.permission_entity import (
    PermissionEntity,
    RoleEntity,
    RoleWithPermissionsEntity,
)
from user.domain.ports.permission_port import (
    PermissionCheckPort,
    PermissionManagementPort,
    RoleManagementPort,
)
from user.models import RoleProfile, UserProfile, UserRole
from user.services.scope_access import scope_model

# Global cache for UserProfile ContentType to avoid repeated DB queries
_USER_PROFILE_CONTENT_TYPE = None


def _get_user_profile_content_type():
    """
    Get cached ContentType for UserProfile model.

    Caches the ContentType on first call to avoid repeated database queries.
    This is called in nearly every permission operation.

    Returns:
        ContentType for UserProfile model
    """
    global _USER_PROFILE_CONTENT_TYPE
    if _USER_PROFILE_CONTENT_TYPE is None:
        _USER_PROFILE_CONTENT_TYPE = ContentType.objects.get_for_model(UserProfile)
    return _USER_PROFILE_CONTENT_TYPE


class PermissionRepository(PermissionCheckPort, PermissionManagementPort, RoleManagementPort):
    """Repository implementing permission checking, permission management, and role management"""

    # ===== Permission Checking Methods =====

    def get_user_roles(self, user_id: int) -> list[str]:
        """
        Get list of role names for a user.

        Query: SELECT name FROM auth_group
               JOIN auth_user_groups ON auth_group.id = auth_user_groups.group_id
               WHERE auth_user_groups.user_id = ?
        """
        try:
            user = User.objects.get(id=user_id)
            return list(user.groups.values_list("name", flat=True))
        except User.DoesNotExist:
            return []

    def role_has_permission(self, role_name: str, permission_code: str) -> bool:
        """
        Check if role has a specific permission.

        Query: SELECT COUNT(*) FROM auth_group_permissions
               JOIN auth_permission ON auth_group_permissions.permission_id = auth_permission.id
               WHERE auth_group_permissions.group_id = (SELECT id FROM auth_group WHERE name = ?)
               AND auth_permission.codename = ?
        """
        try:
            group = Group.objects.get(name=role_name)
            content_type = _get_user_profile_content_type()

            return group.permissions.filter(
                codename=permission_code, content_type=content_type
            ).exists()
        except Group.DoesNotExist:
            return False

    def is_superuser(self, user_id: int) -> bool:
        """
        Check if user is a superuser.
        Uses Django's optimized user caching.
        """
        try:
            user = User.objects.get(id=user_id)
            return user.is_superuser
        except User.DoesNotExist:
            return False

    def user_has_permission(self, user_id: int, permission_code: str) -> bool:
        """
        Does this user's role grant this permission at all?

        Every @require_permission call lands here first, unconditionally.
        Role -> permission is Django's own has_perm(), reading
        Group.permissions — correct because the assignment path keeps
        user.groups synced to exactly the one role in UserRole (see
        assign_role_to_user).

        This does NOT check scope. Whether the caller's assignment covers a
        specific resource is a separate, narrower question, asked only by
        endpoints that declare `scope=`/`scope_from_url=` on the decorator,
        and answered by user.services.scope_access.can_access — see
        common/decorators/permission_decorator.py.

        Args:
            user_id: auth_user id (UserRole.user is a FK to User, not UserProfile).
            permission_code: bare codename, e.g. "user_can_view".

        Returns:
            True if the user's role grants this permission.
        """
        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            return False

        if user.is_superuser:
            return True

        return user.has_perm(f"user.{permission_code}")

    # ===== Permission Management Methods =====

    @transaction.atomic
    def create_permission(self, permission: PermissionEntity) -> PermissionEntity:
        """
        Create a new permission.

        Creates in: auth_permission
        """
        content_type = _get_user_profile_content_type()

        perm, created = Permission.objects.get_or_create(
            codename=permission.code,
            content_type=content_type,
            defaults={"name": permission.description},
        )

        return PermissionEntity(id=perm.id, code=perm.codename, description=perm.name)

    def get_permission(self, permission_code: str) -> PermissionEntity | None:
        """
        Get a permission by code.

        Query: SELECT * FROM auth_permission WHERE codename = ?
        """
        try:
            content_type = _get_user_profile_content_type()
            perm = Permission.objects.get(codename=permission_code, content_type=content_type)

            return PermissionEntity(id=perm.id, code=perm.codename, description=perm.name)
        except Permission.DoesNotExist:
            return None

    def get_permission_by_id(self, permission_id: int) -> PermissionEntity | None:
        """
        Get a permission by ID.

        Query: SELECT * FROM auth_permission WHERE id = ?
        """
        try:
            content_type = _get_user_profile_content_type()
            perm = Permission.objects.get(id=permission_id, content_type=content_type)

            return PermissionEntity(id=perm.id, code=perm.codename, description=perm.name)
        except Permission.DoesNotExist:
            return None

    def list_permissions(
        self, search: str | None = None, page: int = 1, page_size: int = 10
    ) -> dict:
        """
        List all permissions with pagination.

        Query: SELECT * FROM auth_permission WHERE content_type_id = ?
        """
        content_type = _get_user_profile_content_type()
        queryset = Permission.objects.filter(content_type=content_type)
        if search:
            queryset = queryset.filter(Q(codename__icontains=search) | Q(name__icontains=search))
        queryset = queryset.order_by("id").values("id", "codename", "name")

        # Use the common utility for pagination
        paginated_data = Paginator.paginate_queryset(queryset, page, page_size)

        # Ensure results are formatted as needed (they are already dicts from paginate_queryset)
        # But we can refine them if we want specific field names (codename -> code, name -> description)
        paginated_data["results"] = [
            {"id": perm["id"], "code": perm["codename"], "description": perm["name"]}
            for perm in paginated_data["results"]
        ]

        return paginated_data

    @transaction.atomic
    def update_permission(self, permission_id: int, description: str) -> PermissionEntity:
        """
        Update a permission's description.

        Updates: auth_permission
        """
        try:
            content_type = _get_user_profile_content_type()
            perm = Permission.objects.get(id=permission_id, content_type=content_type)

            perm.name = description
            perm.save(update_fields=["name"])

            return PermissionEntity(id=perm.id, code=perm.codename, description=perm.name)
        except Permission.DoesNotExist:
            raise ObjectNotFoundException(f"Permission with id '{permission_id}' not found")

    def delete_permission(self, permission_id: int) -> bool:
        """
        Delete a permission by ID.

        Deletes from:
        - auth_permission
        - auth_group_permissions (cascade)
        """
        content_type = _get_user_profile_content_type()
        deleted_count, _ = Permission.objects.filter(
            id=permission_id, content_type=content_type
        ).delete()
        return deleted_count > 0

    # ===== Role Management Methods =====

    @transaction.atomic
    def create_role(self, role: RoleEntity) -> RoleEntity:
        """
        Create a new role.

        Creates:
        - auth_group (role)
        - user_roleprofile (description)
        """
        group, created = Group.objects.get_or_create(name=role.name)
        RoleProfile.objects.update_or_create(
            group=group, defaults={"description": role.description or ""}
        )

        return RoleEntity(id=group.id, name=group.name, description=role.description or "")

    def role_name_exists(self, name: str, exclude_id: int | None = None) -> bool:
        """
        Case-insensitive check for whether a role name is already taken.

        Group.name's DB-level unique constraint is case-sensitive (default
        Postgres collation), so "Editor" and "editor" would otherwise both
        pass as unique — this is the app-level check that actually prevents
        that collision.
        """
        queryset = Group.objects.filter(name__iexact=name)
        if exclude_id is not None:
            queryset = queryset.exclude(id=exclude_id)
        return queryset.exists()

    def get_role(self, role_name: str) -> RoleEntity | None:
        """
        Get a role by name with its permissions.

        Query: SELECT * FROM auth_group WHERE name = ?
               Plus join to get permissions
        """
        try:
            group = (
                Group.objects.select_related("role_profile")
                .prefetch_related("permissions")
                .get(name=role_name)
            )
            content_type = _get_user_profile_content_type()

            # Get permission codes for this role
            permission_codes = [
                perm.codename
                for perm in group.permissions.all()
                if perm.content_type_id == content_type.id
            ]

            return RoleWithPermissionsEntity(
                id=group.id,
                name=group.name,
                description=self._role_description(group),
                permission_codes=permission_codes,
            )
        except Group.DoesNotExist:
            return None

    @staticmethod
    def _role_description(group: Group) -> str:
        """Groups created before RoleProfile existed have no row here."""
        try:
            return group.role_profile.description
        except RoleProfile.DoesNotExist:
            return ""

    def get_role_by_id(self, role_id: int) -> RoleEntity | None:
        """
        Get a role by ID with its permissions.
        """
        try:
            group = (
                Group.objects.select_related("role_profile")
                .prefetch_related("permissions")
                .get(id=role_id)
            )
            content_type = _get_user_profile_content_type()

            permission_codes = [
                perm.codename
                for perm in group.permissions.all()
                if perm.content_type_id == content_type.id
            ]

            return RoleWithPermissionsEntity(
                id=group.id,
                name=group.name,
                description=self._role_description(group),
                permission_codes=permission_codes,
            )
        except Group.DoesNotExist:
            return None

    def lookup_roles(self, search: str | None = None, page: int = 1, page_size: int = 10) -> dict:
        """Lean {id, label} page of roles, for role pickers.

        The full roles list has no search at all, which is awkward given a role
        picker is the most likely consumer of one.
        """
        return lookup_page(
            Group.objects.all(),
            label="name",
            page=page,
            page_size=page_size,
            search=search,
            search_fields=("name",),
        )

    def list_roles(self, page: int = 1, page_size: int = 10) -> dict:
        """
        List all roles with their permissions and pagination.

        Optimized query: Uses prefetch_related to avoid N+1 queries.
        """
        queryset = (
            Group.objects.select_related("role_profile")
            .prefetch_related("permissions")
            .all()
            .order_by("id")
        )
        content_type = _get_user_profile_content_type()

        # Manually paginate to preserve prefetch_related (paginate_queryset would call .values())
        total_count = queryset.count()
        offset = (page - 1) * page_size
        groups = queryset[offset : offset + page_size]

        formatted_results = []
        for group in groups:
            permission_codes = [
                perm.codename
                for perm in group.permissions.all()
                if perm.content_type_id == content_type.id
            ]

            formatted_results.append(
                {
                    "id": group.id,
                    "name": group.name,
                    "description": self._role_description(group),
                    "permission_codes": permission_codes,
                }
            )

        return {
            "links": {"next": None, "previous": None},
            "total_pages": Paginator.calculate_total_pages(total_count, page_size),
            "count": total_count,
            "current_page": page,
            "page_size": page_size,
            "results": formatted_results,
        }

    @transaction.atomic
    def update_role(self, id: int, role: RoleEntity) -> RoleEntity:
        """
        Update a role's name and/or description.

        Note: Permissions are managed by dedicated role-permission flows.
        """
        try:
            group = Group.objects.prefetch_related("permissions").get(id=id)
        except Group.DoesNotExist:
            raise ObjectNotFoundException(f"Role with id '{id}' not found")

        if role.name != group.name:
            group.name = role.name
            group.save(update_fields=["name"])

        RoleProfile.objects.update_or_create(
            group=group, defaults={"description": role.description or ""}
        )

        content_type = _get_user_profile_content_type()
        permission_codes = [
            perm.codename
            for perm in group.permissions.all()
            if perm.content_type_id == content_type.id
        ]

        return RoleWithPermissionsEntity(
            id=group.id,
            name=group.name,
            description=role.description or "",
            permission_codes=permission_codes,
        )

    @transaction.atomic
    def assign_permissions_to_role(self, role_id: int, permission_codes: list[str]) -> RoleEntity:
        """
        Replace a role's permissions with the provided permission codes.
        """
        try:
            group = Group.objects.prefetch_related("permissions").get(id=role_id)
            content_type = _get_user_profile_content_type()
        except Group.DoesNotExist:
            raise ObjectNotFoundException(f"Role with id '{role_id}' not found")

        permissions = list(
            Permission.objects.filter(codename__in=permission_codes, content_type=content_type)
        )

        found_codes = {permission.codename for permission in permissions}
        requested_codes = set(permission_codes)
        missing_codes = sorted(requested_codes - found_codes)
        if missing_codes:
            raise ValidationException(f"Permission codes not found: {', '.join(missing_codes)}")

        group.permissions.set(permissions)

        return RoleWithPermissionsEntity(
            id=group.id,
            name=group.name,
            description=self._role_description(group),
            permission_codes=[permission.codename for permission in permissions],
        )

    def delete_role(self, role_id: int) -> bool:
        """
        Delete a role by ID.

        Deletes from:
        - auth_group
        - auth_group_permissions (cascade)
        - auth_user_groups (cascade)
        """
        deleted_count, _ = Group.objects.filter(id=role_id).delete()
        return deleted_count > 0

    @staticmethod
    def _clear_perm_cache(user: User) -> None:
        """
        Drop Django's per-request permission cache after changing user.groups.

        has_perm() memoises the resolved permission set on the user instance the
        first time it is called. Without this, any permission check later in the
        same request — the audit log, a follow-up check, a serializer — would
        answer from the pre-assignment groups.
        """
        for attr in ("_perm_cache", "_user_perm_cache", "_group_perm_cache"):
            if hasattr(user, attr):
                delattr(user, attr)

    @transaction.atomic
    def assign_role_to_user(
        self, user_id: int, role_id: int, scope_type: str = "global", scope_id: int | None = None
    ) -> bool:
        """
        Give a user their role, and keep the two stores that describe it in step.

        Writes both:
          - UserRole  — the assignment record: which role, at which scope.
          - user.groups — set to exactly this one Group, so Django's has_perm()
            (which never reads UserRole) resolves the same role the assignment
            says. `.set([group])` rather than `.add()`: extra memberships would
            grant permissions UserRole knows nothing about, silently widening
            access beyond what the assignment screen shows.

        One row per user, so this replaces any previous assignment rather than
        accumulating — update_or_create matches user being a OneToOneField.

        scope_id is not database-FK-backed (see the UserRole docstring), so
        this validates the entity exists at assignment time: the one point
        where a dangling reference could otherwise be created outright rather
        than merely surviving a later deletion elsewhere.

        Atomic: leaving UserRole and auth_user_groups disagreeing is exactly the
        split-brain this design exists to avoid.

        Args:
            scope_type: "global" (default) or a key of settings.RBAC_SCOPE_MODELS.
            scope_id: the entity's id when scope_type isn't "global". Forced to
                None when scope_type is "global", matching the check constraint.
        """
        try:
            user = User.objects.get(id=user_id)
            group = Group.objects.get(id=role_id)
        except (User.DoesNotExist, Group.DoesNotExist):
            return False

        if scope_type == UserRole.SCOPE_GLOBAL:
            scope_id = None
        else:
            model = scope_model(scope_type)
            if model is None or scope_id is None or not model.objects.filter(id=scope_id).exists():
                return False

        UserRole.objects.update_or_create(
            user=user,
            defaults={"role": group, "scope_type": scope_type, "scope_id": scope_id},
        )
        user.groups.set([group])
        self._clear_perm_cache(user)
        return True

    @transaction.atomic
    def remove_role_from_user(self, user_id: int, role_id: int) -> bool:
        """
        Remove a user's role, clearing both stores assign_role_to_user writes.

        groups.clear() rather than remove(group): the invariant is "exactly the
        role in UserRole, nothing else", so once that row is gone the user holds
        no role at all. Leaving a stray membership behind would keep granting
        permissions after the assignment was revoked.
        """
        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            return False

        deleted_count, _ = UserRole.objects.filter(user_id=user_id, role_id=role_id).delete()
        user.groups.clear()
        self._clear_perm_cache(user)
        return deleted_count > 0

    # Scoped assignment used to live here as a second set of methods keyed on a
    # scope_type string. They are gone: assign_role_to_user/remove_role_from_user
    # above now carry scope_id and are the only assignment path, and the
    # /api/v1/user-roles/ endpoints read through UserRoleRepository. Nothing
    # outside this class ever called them.
