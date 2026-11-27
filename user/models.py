from django.contrib.auth.models import Group, User
from django.contrib.postgres.indexes import GinIndex
from django.db import models
from django.utils.translation import gettext_lazy as _

from common.managers import SoftDeleteManager


class UserProfile(models.Model):
    GENDER_CHOICES = [
        ("Male", _("Male")),
        ("Female", _("Female")),
        ("Other", _("Other")),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    username = models.CharField(max_length=150, blank=True)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    first_name_ne = models.CharField(max_length=64, blank=True, null=True)
    last_name_ne = models.CharField(max_length=64, blank=True, null=True)
    middle_name = models.CharField(max_length=64, blank=True, null=True)
    middle_name_ne = models.CharField(max_length=64, blank=True, null=True)
    gender = models.CharField(max_length=15, choices=GENDER_CHOICES, default="Male")
    phone = models.CharField(max_length=64, blank=True, null=True)
    office_number = models.CharField(max_length=64, blank=True, null=True)
    address = models.CharField(max_length=500, blank=True, null=True)

    image = models.ImageField(upload_to="profile/image/", null=True, blank=True)
    thumbnail = models.ImageField(
        upload_to="profile/thumbnail/", null=True, blank=True, editable=False
    )

    is_deleted = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Custom manager that filters deleted records automatically
    objects = SoftDeleteManager()

    class Meta:
        indexes = [
            # Trigram indexes for fast similarity search (3+ chars)
            GinIndex(
                name="userprofile_username_trgm", fields=["username"], opclasses=["gin_trgm_ops"]
            ),
            GinIndex(name="userprofile_email_trgm", fields=["email"], opclasses=["gin_trgm_ops"]),
            GinIndex(
                name="userprofile_firstname_trgm",  # NEW
                fields=["first_name"],
                opclasses=["gin_trgm_ops"],
            ),
            # B-tree index for ordering by created_at
            models.Index(fields=["-created_at"], name="userprofile_created_idx"),
            # Index for soft delete filtering
            models.Index(fields=["is_deleted"], name="userprofile_is_deleted_idx"),
        ]

    def __str__(self):
        status = " (deleted)" if self.is_deleted else ""
        return f"{self.user.username}{status}"


class PasswordResetToken(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    token = models.CharField(max_length=255, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        # Never render the token itself — it is a live credential.
        return f"Password reset for user {self.user_id} at {self.created_at:%Y-%m-%d %H:%M}"


class UserRole(models.Model):
    """
    A user's single role assignment, and the scope it applies to.

    One row per user — `user` is a OneToOneField, so "does this user hold a
    role at all" and "replace their role" are both a single-row lookup.

    Scope is polymorphic on purpose: `scope_type` names which kind of thing
    the role is scoped to ("global", or a key of settings.RBAC_SCOPE_MODELS
    such as "organization"/"project"), and `scope_id` is that thing's plain
    integer id. Adding a new scope level is a new RBAC_SCOPE_MODELS entry, not
    a new column — the alternative (a nullable FK column per level) stops
    scaling past two or three levels.

    Deliberately NOT a database FK: the model a given scope_type points at can
    be a different app per project (or absent, if that app was deleted), so
    there is nothing stable to point a FK at. The value is never trusted as a
    result — every check resolves it against the real table
    (user/services/scope_access.py), so a dangling scope_id (its entity was
    deleted, or its scope_type's app was removed) makes the role fail closed,
    never silently wrong. Assignment validates the entity exists at write time
    (PermissionRepository.assign_role_to_user); the tenancy app's delete paths
    clear any UserRole pointing at what they delete, since there is no
    database cascade to do it for them.

    This table records the assignment; it is not what answers "does this role
    grant permission X". That stays Django's own Group.permissions, reached via
    user.has_perm() — the assignment path keeps user.groups synced to exactly
    this one role so has_perm() has one unambiguous answer. See
    PermissionRepository.assign_role_to_user and rules/rbac.md.
    """

    SCOPE_GLOBAL = "global"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="user_role")
    role = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="user_roles")
    scope_type = models.CharField(max_length=50, default=SCOPE_GLOBAL)
    scope_id = models.IntegerField(
        null=True,
        blank=True,
        help_text="Plain id of the scope_type entity. NULL only when scope_type is 'global'.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            # scope_id is NULL exactly when scope_type is "global", and set
            # otherwise. Enforced by the database, not just at assignment
            # time, so a bug elsewhere can't leave a role in a state
            # scope_access.can_access was never written to handle.
            models.CheckConstraint(
                condition=(
                    models.Q(scope_type="global", scope_id__isnull=True)
                    | (~models.Q(scope_type="global") & models.Q(scope_id__isnull=False))
                ),
                name="userrole_scope_id_matches_type",
            ),
        ]
        indexes = [
            models.Index(fields=["scope_type", "scope_id"], name="userrole_scope_idx"),
        ]
        verbose_name = _("User Role")
        verbose_name_plural = _("User Roles")

    def __str__(self):
        scope_str = (
            "global"
            if self.scope_type == self.SCOPE_GLOBAL
            else f"{self.scope_type}:{self.scope_id}"
        )
        return f"{self.user.username} - {self.role.name} ({scope_str})"


class RoleProfile(models.Model):
    """
    Description storage for a role.

    A role IS a Django Group (see rules/rbac.md) — Group has no description
    column, so this one-to-one row is where PermissionRepository persists it.
    Older groups created before this model existed have no row here; readers
    must fall back to "" rather than assume one exists.
    """

    group = models.OneToOneField(Group, on_delete=models.CASCADE, related_name="role_profile")
    description = models.CharField(max_length=255, blank=True, default="")

    def __str__(self):
        return f"{self.group.name} description"
