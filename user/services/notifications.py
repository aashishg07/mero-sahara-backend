"""
Notification Service Implementation

Implements NotificationServicePort for sending emails via Celery.
This is infrastructure layer - framework dependencies are allowed.
"""

from django.conf import settings
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from user.domain.entity.user_entity import UserEntity
from user.domain.ports.notification_port import NotificationServicePort
from user.tasks.email import (
    send_account_activation_email,
    send_account_invite_email,
    send_password_reset_email,
)


class CeleryNotificationService(NotificationServicePort):
    """
    Celery-based implementation of NotificationServicePort.

    Sends emails asynchronously using Celery tasks.
    """

    def send_welcome_email(self, user: UserEntity) -> None:
        """
        Send the account-activation email to a newly registered user.

        Builds the real, tokenized activation URL. This link previously
        pointed at bare LOGIN_URL with no uid and no token, which meant the
        /email-verification/ endpoint was unreachable from email and the
        activation flow existed only as scaffolding.

        Link construction lives here, in infrastructure, because it needs
        Django's token generator and URL encoding — the use case only asks
        for "the welcome email for this user" and stays framework-free.
        """
        if not user.email:
            return

        activation_link = self._build_activation_link(user.id)

        send_account_activation_email.delay(
            email=user.email, username=user.username, activation_link=activation_link
        )

    @staticmethod
    def _build_activation_link(user_id: int) -> str:
        """
        Build /api/v1/auth/email-verification/<uidb64>/<token>/ for a user.

        Uses BACKEND_URL, not LOGIN_URL: the link has to hit this service's
        endpoint, which activates the account and then redirects the browser
        on to the frontend login page.
        """
        from django.contrib.auth.models import User

        from user.services.token_generator import account_activation_token

        user = User.objects.get(id=user_id)
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = account_activation_token.make_token(user)
        base = getattr(settings, "BACKEND_URL", "http://localhost:8000").rstrip("/")

        return f"{base}/api/v1/auth/email-verification/{uid}/{token}/"

    def send_password_reset_email(self, email: str, username: str, reset_link: str) -> None:
        """
        Send password reset email.

        Args:
            email: Recipient email
            username: User's username for personalization
            reset_link: Password reset link
        """
        send_password_reset_email.delay(email=email, username=username, reset_link=reset_link)

    def send_account_invite_email(
        self,
        email: str,
        username: str,
        set_password_link: str,
        inviter_name: str | None = None,
    ) -> None:
        """
        Email an admin-created user a single-use link to set their own password.

        Args:
            email: Recipient email
            username: The account's username, shown in the email
            set_password_link: Fully-built single-use set-password URL
            inviter_name: Who created the account, shown if provided
        """
        send_account_invite_email.delay(
            email=email,
            username=username,
            set_password_link=set_password_link,
            inviter_name=inviter_name,
        )

    def send_activation_email(self, email: str, username: str, activation_link: str) -> None:
        """
        Send an account activation email for a caller-supplied link.

        Args:
            email: Recipient email
            username: User's username
            activation_link: Fully-built activation URL
        """
        send_account_activation_email.delay(
            email=email, username=username, activation_link=activation_link
        )
