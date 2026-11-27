"""
Admin invite flow: create an account for someone else, they set their own
password via a single-use emailed link, which also activates the account.

The point of the design is that no password is ever chosen by the admin or
put in an email, so several of these tests assert absences.
"""

import re

import pytest
from django.contrib.auth.models import Permission, User
from django.contrib.contenttypes.models import ContentType
from django.core import mail
from django.urls import reverse

from common.utils.email_context import get_email_branding_context
from user.models import UserProfile

INVITE_PAYLOAD = {
    "username": "invitee",
    "email": "invitee@example.com",
    "first_name": "In",
    "last_name": "Vitee",
}


@pytest.fixture
def inviter(make_user):
    """A non-superuser holding user_can_create."""
    actor = make_user(username="inviter", email="inviter@example.com")
    ct = ContentType.objects.get_for_model(UserProfile)
    perm, _ = Permission.objects.get_or_create(
        codename="user_can_create",
        content_type=ct,
        defaults={"name": "Can invite new users"},
    )
    actor.user_permissions.add(perm)
    return actor


@pytest.fixture
def mailbox(settings):
    """Actually deliver mail into locmem, overriding the autouse _no_emails."""
    settings.SEND_EMAILS = True
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.CELERY_TASK_ALWAYS_EAGER = True
    return mail.outbox


@pytest.mark.django_db
class TestInviteEndpointAuthorization:
    def test_unauthenticated_is_rejected(self, api_client):
        response = api_client.post(reverse("user-invite"), INVITE_PAYLOAD)
        assert response.status_code == 401

    def test_without_permission_is_forbidden(self, api_client, make_user):
        actor = make_user(username="nopermission")
        api_client.force_authenticate(user=actor)

        response = api_client.post(reverse("user-invite"), INVITE_PAYLOAD)
        assert response.status_code == 403
        assert not User.objects.filter(username="invitee").exists()

    def test_permission_holder_can_invite(self, api_client, inviter):
        api_client.force_authenticate(user=inviter)

        response = api_client.post(reverse("user-invite"), INVITE_PAYLOAD)
        assert response.status_code == 201


@pytest.mark.django_db
class TestInvitedAccountState:
    def test_account_is_inactive_with_no_usable_password(self, api_client, inviter):
        api_client.force_authenticate(user=inviter)
        api_client.post(reverse("user-invite"), INVITE_PAYLOAD)

        invited = User.objects.get(username="invitee")
        assert invited.is_active is False
        assert invited.has_usable_password() is False, (
            "an invited account must have no password at all — that absence is "
            "what marks it as never-set-up"
        )

    def test_duplicate_email_conflicts(self, api_client, inviter, make_user):
        make_user(username="existing", email="invitee@example.com")
        api_client.force_authenticate(user=inviter)

        response = api_client.post(reverse("user-invite"), INVITE_PAYLOAD)
        assert response.status_code == 409


@pytest.mark.django_db
class TestInviteEmail:
    def test_email_contains_a_link_and_never_a_password(self, api_client, inviter, mailbox):
        api_client.force_authenticate(user=inviter)
        api_client.post(reverse("user-invite"), INVITE_PAYLOAD)

        assert len(mailbox) == 1
        message = mailbox[0]
        html = message.alternatives[0][0]

        assert "/set-password/" in html
        # Both parts must carry a usable URL — the text part used to lose it.
        assert "/set-password/" in message.body

        # The whole point: no credential in the message.
        for body in (html, message.body):
            assert "password:" not in body.lower()
            assert "temporary password" not in body.lower()

    def test_email_is_branded_and_dated(self, api_client, inviter, mailbox):
        api_client.force_authenticate(user=inviter)
        api_client.post(reverse("user-invite"), INVITE_PAYLOAD)

        branding = get_email_branding_context()
        html = mailbox[0].alternatives[0][0]
        assert branding["app_name"] in html
        assert branding["org_name"] in html
        # Footer year used to render blank because `now` was never in context.
        assert re.search(r"&copy;\s*\d{4}", html)


@pytest.mark.django_db
class TestCompletingTheInvite:
    def _invite_and_get_link(self, api_client, inviter, mailbox):
        api_client.force_authenticate(user=inviter)
        api_client.post(reverse("user-invite"), INVITE_PAYLOAD)
        api_client.force_authenticate(user=None)
        match = re.search(r"/set-password/([^/]+)/([^/\"'\s]+)/", mailbox[0].body)
        assert match, mailbox[0].body
        return match.group(1), match.group(2)

    def test_setting_password_activates_and_allows_login(self, api_client, inviter, mailbox):
        uid, token = self._invite_and_get_link(api_client, inviter, mailbox)

        response = api_client.post(
            reverse("auth:reset-password", kwargs={"uidb64": uid, "token": token}),
            {"new_password": "Invited@1234", "confirm_password": "Invited@1234"},
        )
        assert response.status_code == 200

        invited = User.objects.get(username="invitee")
        assert invited.is_active is True, "completing the invite must activate the account"
        assert invited.has_usable_password() is True

        login = api_client.post(
            reverse("auth:token-login"),
            {"username": "invitee", "password": "Invited@1234"},
        )
        assert login.status_code == 200

    def test_link_is_single_use(self, api_client, inviter, mailbox):
        uid, token = self._invite_and_get_link(api_client, inviter, mailbox)
        url = reverse("auth:reset-password", kwargs={"uidb64": uid, "token": token})
        payload = {"new_password": "Invited@1234", "confirm_password": "Invited@1234"}

        assert api_client.post(url, payload).status_code == 200
        assert api_client.post(url, payload).status_code == 400

    def test_cannot_log_in_before_completing_the_invite(self, api_client, inviter):
        api_client.force_authenticate(user=inviter)
        api_client.post(reverse("user-invite"), INVITE_PAYLOAD)
        api_client.force_authenticate(user=None)

        response = api_client.post(
            reverse("auth:token-login"),
            {"username": "invitee", "password": "anything"},
        )
        assert response.status_code in (401, 403)


@pytest.mark.django_db
class TestOrdinaryResetDoesNotActivate:
    def test_deactivated_user_cannot_reactivate_via_forgot_password(self, api_client, make_user):
        """
        Guards the narrow scope of the invite-completion activation. An
        account an admin deactivated still has a usable password, so a normal
        password reset must NOT flip it back to active — otherwise "forgot
        password" becomes an un-ban button.
        """
        banned = make_user(username="banned", email="banned@example.com")
        banned.is_active = False
        banned.save(update_fields=["is_active"])

        api_client.post(reverse("auth:forgot-password"), {"email": "banned@example.com"})

        from user.models import PasswordResetToken

        row = PasswordResetToken.objects.get(user=banned)
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode

        uid = urlsafe_base64_encode(force_bytes(banned.id))

        response = api_client.post(
            reverse("auth:reset-password", kwargs={"uidb64": uid, "token": row.token}),
            {"new_password": "Rotated@1234", "confirm_password": "Rotated@1234"},
        )
        assert response.status_code == 200

        banned.refresh_from_db()
        assert banned.is_active is False, "a password reset must never re-activate an account"
