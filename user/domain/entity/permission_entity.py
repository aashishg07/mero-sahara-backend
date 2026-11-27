"""
Permission and Role Entities
Domain data structures for RBAC
"""

from dataclasses import dataclass, field

from common.exceptions import ValidationException


@dataclass
class PermissionEntity:
    """
    Permission entity representing a single permission.

    Business Rules:
    - Code must contain only lowercase letters, numbers, and underscores
    - Code cannot start or end with underscore
    - Recommended format: 'feature_can_action' (e.g., 'role_can_create', 'user_can_delete')
    - Description cannot be empty
    - Description max length 255 characters
    """

    code: str  # e.g., 'role_can_create', 'user_can_delete'
    description: str
    id: int | None = None

    def __post_init__(self):
        """Validate permission on creation"""
        self.validate()

    def validate(self):
        """
        Validate permission business rules.

        Raises:
            ValidationException: If validation rules are violated
        """
        import re

        # Validate code format: underscore-only (lowercase letters, numbers, underscores)
        if not self.code or not self.code.strip():
            raise ValidationException("Permission code cannot be empty")

        if not re.match(r"^[a-z0-9_]+$", self.code):
            raise ValidationException(
                f"Permission code must contain only lowercase letters, numbers, and underscores: {self.code}"
            )

        # Code cannot start or end with underscore
        if self.code.startswith("_") or self.code.endswith("_"):
            raise ValidationException(
                f"Permission code cannot start or end with underscore: {self.code}"
            )

        # Validate code length
        if len(self.code) > 100:
            raise ValidationException(f"Permission code too long (max 100 chars): {self.code}")

        # Validate description
        if not self.description or not self.description.strip():
            raise ValidationException("Permission description cannot be empty")

        if len(self.description) > 255:
            raise ValidationException("Permission description too long (max 255 chars)")


@dataclass
class PermissionUpdateEntity:
    """
    Entity for updating a permission description.

    Business Rules:
    - Description cannot be empty
    - Description max length 255 characters
    """

    description: str

    def __post_init__(self):
        self.validate()

    def validate(self):
        if not self.description or not self.description.strip():
            raise ValidationException("Permission description cannot be empty")

        if len(self.description) > 255:
            raise ValidationException("Permission description too long (max 255 chars)")


@dataclass
class RoleEntity:
    """
    Role entity representing a role.

    Business Rules:
    - Name cannot be empty
    - Name max length 100 characters
    - Cannot use reserved role names (superuser, admin, system)
    """

    name: str
    description: str
    id: int | None = None

    def __post_init__(self):
        """Validate role on creation"""
        self.validate()

    def validate(self):
        """
        Validate role business rules.

        Raises:
            ValidationException: If validation rules are violated
        """
        # Validate name
        if not self.name or not self.name.strip():
            raise ValidationException("Role name cannot be empty")

        if len(self.name) > 100:
            raise ValidationException(f"Role name too long (max 100 chars): {self.name}")

        # Reserved role names
        reserved_names = ["superuser", "system"]
        if self.name.lower() in reserved_names:
            raise ValidationException(f"Cannot use reserved role name: {self.name}")

        # Validate description length
        if self.description and len(self.description) > 255:
            raise ValidationException("Role description too long (max 255 chars)")


@dataclass
class RoleWithPermissionsEntity(RoleEntity):
    """
    Read model for roles that includes assigned permissions.

    Used when returning role details from the repository/API while keeping
    create/update payloads separate from permission assignment flows.
    """

    permission_codes: list[str] = field(default_factory=list)

    def __post_init__(self):
        """Validate role and attached permissions on creation"""
        self.validate()

    def validate(self):
        """
        Validate role business rules plus permission code format.

        Raises:
            ValidationException: If validation rules are violated
        """
        super().validate()
        import re

        for code in self.permission_codes:
            if not code or not code.strip():
                raise ValidationException("Permission code cannot be empty")
            if not re.match(r"^[a-z0-9_]+$", code):
                raise ValidationException(
                    f"Invalid permission code format (must contain only lowercase letters, numbers, and underscores): {code}"
                )
            if code.startswith("_") or code.endswith("_"):
                raise ValidationException(
                    f"Permission code cannot start or end with underscore: {code}"
                )

    def has_permission(self, permission_code: str) -> bool:
        """
        Check if role has specific permission.

        Args:
            permission_code: Permission code to check

        Returns:
            bool: True if role has the permission
        """
        return permission_code in self.permission_codes

    def add_permission(self, permission_code: str):
        """
        Add permission to role (idempotent).

        Args:
            permission_code: Permission code to add

        Raises:
            ValidationException: If permission code format is invalid
        """
        import re

        if not permission_code or not permission_code.strip():
            raise ValidationException("Permission code cannot be empty")

        if not re.match(r"^[a-z0-9_]+$", permission_code):
            raise ValidationException(
                f"Invalid permission code format (must contain only lowercase letters, numbers, and underscores): {permission_code}"
            )

        if permission_code.startswith("_") or permission_code.endswith("_"):
            raise ValidationException(
                f"Permission code cannot start or end with underscore: {permission_code}"
            )

        # Add only if not already present (idempotent)
        if permission_code not in self.permission_codes:
            self.permission_codes.append(permission_code)

    def remove_permission(self, permission_code: str):
        """
        Remove permission from role.

        Args:
            permission_code: Permission code to remove
        """
        if permission_code in self.permission_codes:
            self.permission_codes.remove(permission_code)


@dataclass
class RoleUpdateEntity:
    """
    Entity for updating a role.

    Business Rules:
    - Name, if provided, follows the same rules as RoleEntity's (non-empty,
      max 100 chars, not a reserved name). Omitted (None) means "keep the
      current name" — the usecase fills that in before checking uniqueness.
    - Description max length 255 characters
    """

    description: str | None = None
    name: str | None = None

    def __post_init__(self):
        self.validate()

    def validate(self):
        if self.name is not None:
            if not self.name.strip():
                raise ValidationException("Role name cannot be empty")
            if len(self.name) > 100:
                raise ValidationException(f"Role name too long (max 100 chars): {self.name}")
            if self.name.lower() in ("superuser", "system"):
                raise ValidationException(f"Cannot use reserved role name: {self.name}")

        if self.description and len(self.description) > 255:
            raise ValidationException("Role description too long (max 255 chars)")


@dataclass
class UserRoleEntity:
    """
    A user's role assignment and the scope it applies at.

    Business Rules:
    - One role per user (enforced at the persistence layer: user is a
      OneToOneField)
    - scope_type "global", scope_id None  -> system-wide role, valid anywhere
    - scope_type is a key of settings.RBAC_SCOPE_MODELS, scope_id set -> the
      role applies to that entity, resolved at check time by
      user.services.scope_access.can_access — never trusted as-is

    scope_type/scope_id together, not a single ScopeNode id: which model
    scope_id refers to differs per project (RBAC_SCOPE_MODELS is a settings
    dict, not a fixed hierarchy), so the type has to travel with the id.
    Whether the pair names a real, still-existing entity is a referential
    question, answered by the repository at assignment time — not here.
    """

    user_id: int
    role_id: int
    scope_type: str = "global"
    scope_id: int | None = None
    id: int | None = None
    created_at: str | None = None
    updated_at: str | None = None
