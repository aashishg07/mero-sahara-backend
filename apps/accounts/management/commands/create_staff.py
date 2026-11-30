"""Create an administrator account for the dashboard.

    python manage.py create_staff --email ops@example.com --name "Ops Lead" \
        --role "Super Administrator" [--superuser]

The password is read from --password or prompted for. Roles are the Groups
seeded by migrate (see apps/accounts/roles.py); --superuser additionally sets
is_superuser (bypasses every permission check — use sparingly).
"""

import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import AccountProfile


class Command(BaseCommand):
    help = "Create (or update) an administrative user with one or more roles."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--name", required=True)
        parser.add_argument("--role", action="append", default=[], help="Group name; repeatable")
        parser.add_argument("--password")
        parser.add_argument("--superuser", action="store_true")

    def handle(self, *args, **opts):
        User = get_user_model()
        email = opts["email"].strip().lower()
        groups = []
        for name in opts["role"]:
            group = Group.objects.filter(name=name).first()
            if group is None:
                known = ", ".join(Group.objects.values_list("name", flat=True))
                raise CommandError(f"Unknown role {name!r}. Known roles: {known}")
            groups.append(group)
        if not groups and not opts["superuser"]:
            raise CommandError("Give at least one --role (or --superuser)")
        password = opts["password"] or getpass.getpass("Password: ")
        user, created = User.objects.get_or_create(username=email[:150], defaults={"email": email})
        user.email = email
        user.set_password(password)
        user.is_active = True
        user.is_superuser = opts["superuser"] or user.is_superuser
        user.is_staff = True  # Django admin site access
        user.save()
        AccountProfile.objects.update_or_create(
            user=user,
            defaults={
                "user_type": AccountProfile.UserType.ADMIN,
                "full_name": opts["name"],
                "is_email_verified": True,
            },
        )
        user.groups.set(groups)
        self.stdout.write(
            self.style.SUCCESS(f"{'Created' if created else 'Updated'} staff user {email}")
        )
