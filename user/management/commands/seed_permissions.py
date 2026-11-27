"""
Seed all boilerplate permissions into the database.

Idempotent — safe to re-run on existing databases.

Usage:
    python manage.py seed_permissions
"""

from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand

from user.models import UserProfile

# All boilerplate permissions.
# Format: (codename, human-readable name)
PERMISSIONS = [
    # ── user ──────────────────────────────────────────────────────────────
    ("user_can_view", "Can view user list and profiles"),
    # Gates the admin invite endpoint (POST /api/v1/users/invite/).
    ("user_can_create", "Can invite new users"),
    # Checked inline (not via @require_permission) in
    # UserViewSet.partial_update — owner OR superuser OR this permission.
    ("user_can_update", "Can update other users' profiles"),
    ("user_can_delete", "Can soft-delete users"),
    ("user_can_restore", "Can restore soft-deleted users"),
    ("user_can_view_deleted", "Can view list of soft-deleted users"),
    # Gates hard_delete (irreversible). Granted to nobody by default —
    # superusers pass every RBAC check regardless (PermissionRepository.
    # is_superuser), so this only matters for granting a non-superuser
    # system-admin role permanent-deletion access, which is a per-project
    # decision, not a boilerplate default.
    ("user_can_hard_delete", "Can permanently delete users (irreversible)"),
    # ── role ──────────────────────────────────────────────────────────────
    ("role_can_create", "Can create roles"),
    ("role_can_view", "Can view roles"),
    ("role_can_update", "Can update roles"),
    ("role_can_delete", "Can delete roles"),
    ("role_can_assign", "Can assign roles to users"),
    ("role_can_remove", "Can remove roles from users"),
    # ── permission ────────────────────────────────────────────────────────
    # Only *viewing* is grantable. Create/update/delete are @require_superuser
    # (see PermissionViewSet) and deliberately have no codename: every
    # permission code is hardcoded into a @require_permission(...) call in
    # source, so minting one at runtime gates nothing, and renaming or deleting
    # one silently breaks whatever endpoint referenced it. Listing them, by
    # contrast, is what the role-editing UI needs.
    ("permission_can_view", "Can view permissions"),
    # ── activity_log ──────────────────────────────────────────────────────
    ("activity_log_can_view", "Can view activity logs"),
    # ── document ──────────────────────────────────────────────────────────
    ("document_can_create", "Can create documents"),
    ("document_can_view", "Can view documents"),
    ("document_can_edit", "Can edit documents"),
    ("document_can_delete", "Can delete documents"),
    # ── dashboard ─────────────────────────────────────────────────────────
    # No longer consulted by any frontend route guard — the developer
    # console (/admin-dashboard) is superuser-only now, permission-bypass
    # retired. Left seeded rather than removed: harmless, and removing a
    # seeded Permission row is a destructive migration for no benefit.
    ("dashboard_can_access", "Can access the dashboard (frontend route guard)"),
    # ── siteinfo ──────────────────────────────────────────────────────────
    ("siteinfo_can_update", "Can update site branding and self-signup toggle"),
    # ── tenancy ───────────────────────────────────────────────────────────
    # Only meaningful when the optional tenancy app is installed. Seeded
    # regardless — an unused permission row is inert, and seeding
    # conditionally would make the count depend on installed apps, which is
    # worse to reason about. Granted to nobody by default; superusers pass
    # every check anyway.
    ("organization_can_view", "Can view organizations"),
    ("organization_can_create", "Can create organizations"),
    ("organization_can_update", "Can rename organizations and manage their roles"),
    ("organization_can_delete", "Can delete an organization and every project under it"),
    ("project_can_view", "Can view projects"),
    ("project_can_create", "Can create projects"),
    ("project_can_update", "Can rename projects"),
    ("project_can_delete", "Can delete projects"),
    # Task is a leaf one level below Project — not itself a key of
    # RBAC_SCOPE_MODELS, since nothing is ever assigned a role scoped to a
    # task. It only demonstrates ancestor-column reachability; see
    # tenancy/models.py::Task.
    ("task_can_view", "Can view tasks"),
    ("task_can_create", "Can create tasks"),
    ("task_can_delete", "Can delete tasks"),
]


class Command(BaseCommand):
    help = "Seed all boilerplate permissions (idempotent)."

    def handle(self, *args, **options):
        content_type = ContentType.objects.get_for_model(UserProfile)

        created_count = 0
        skipped_count = 0

        self.stdout.write("Seeding permissions...")

        for codename, name in PERMISSIONS:
            _, created = Permission.objects.get_or_create(
                codename=codename,
                content_type=content_type,
                defaults={"name": name},
            )
            if created:
                self.stdout.write(f"  created  {codename}")
                created_count += 1
            else:
                self.stdout.write(f"  skipped  {codename}")
                skipped_count += 1

        total = len(PERMISSIONS)
        self.stdout.write(
            self.style.SUCCESS(
                f"\nDone. {total} permissions total "
                f"({created_count} created, {skipped_count} skipped)."
            )
        )
