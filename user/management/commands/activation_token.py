"""
Print or apply account-activation / password-reset links for a user.

Test-support tooling. Deliberately a management command rather than an HTTP
endpoint: minting or disclosing these tokens over HTTP — even behind a
DEBUG check — turns one misconfigured deployment into an account-takeover
primitive, and this boilerplate is inherited by every downstream project.
A command can only be run by someone who already has shell access.

Usage:
    python manage.py activation_token user@example.com              # print the link
    python manage.py activation_token user@example.com --activate   # activate directly
    python manage.py activation_token user@example.com --reset      # password-reset link
"""

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from user.db.repository.auth_repo import PasswordResetTokenRepo
from user.services.token_generator import account_activation_token


class Command(BaseCommand):
    help = "Print an activation link for a user, or activate them outright (test support)."

    def add_arguments(self, parser):
        parser.add_argument("email", help="Email address of the target user")
        parser.add_argument(
            "--activate",
            action="store_true",
            help="Activate the account immediately instead of printing a link",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Print a password-reset link (and persist the token) instead",
        )

    def handle(self, *args, **options):
        email = options["email"]

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            raise CommandError(f"No user with email {email!r}")
        except User.MultipleObjectsReturned:
            raise CommandError(f"More than one user has email {email!r}; cannot disambiguate")

        if options["reset"]:
            self._emit_reset_link(user)
            return

        if options["activate"]:
            if user.is_active:
                self.stdout.write(f"{email} is already active.")
                return
            user.is_active = True
            user.save(update_fields=["is_active"])
            self.stdout.write(self.style.SUCCESS(f"Activated {email}."))
            return

        self._emit_activation_link(user)

    def _emit_activation_link(self, user):
        if user.is_active:
            self.stdout.write(
                self.style.WARNING(
                    f"{user.email} is already active — the token below will not validate, "
                    "because the generator hashes is_active."
                )
            )
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = account_activation_token.make_token(user)
        # Built from BACKEND_URL, the same way the emailed link is, so this
        # command exercises the real URL construction instead of a lookalike.
        self.stdout.write(f"{settings.BACKEND_URL}/api/v1/auth/email-verification/{uid}/{token}/")

    def _emit_reset_link(self, user):
        repo = PasswordResetTokenRepo()
        token = repo.generate_reset_token(user.pk)
        # Persist it — reset_password validates against the stored row, not
        # just the signature, so printing an unsaved token would be useless.
        repo.create_token(user.pk, token)
        uid = repo.encode_uid(user.pk)
        # Must be built from RESET_PASSWORD_URL exactly as the email is. This
        # used to hardcode "/reset-password/{uid}/{token}/", which quietly made
        # the command — and the e2e suite that reads it — the only consumer
        # that never saw the configured value. A trailing slash in the setting
        # produced a double slash in every real email (a 404 for the user)
        # while the tests, building their own clean path, stayed green.
        self.stdout.write(f"{settings.RESET_PASSWORD_URL}/{uid}/{token}/")
