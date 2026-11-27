"""
Notification (email) port.

One port, deliberately. There used to be two different classes both named
NotificationServicePort — one in user_port.py declaring only
send_welcome_email, one in auth_user_port.py declaring the reset/activation
pair — with a single concrete class satisfying the union of both. Because they
were Protocols, nothing checked that, and UserUseCase.invite_user could call
send_account_invite_email even though neither port declared it.

Splitting by "which usecase uses it" bought nothing: one implementation
(CeleryNotificationService) provides all four, and any replacement has to
provide all four too.
"""

from abc import ABC, abstractmethod

from user.domain.entity.user_entity import UserEntity


class NotificationServicePort(ABC):
    """
    Interface for the notification/email service.

    Lets email delivery be swapped (Celery, SES, SendGrid, a test double)
    without touching business logic.
    """

    @abstractmethod
    def send_welcome_email(self, user: UserEntity) -> None:
        """
        Send a welcome email to a newly registered user.

        Used by: UserUseCase.create_user
        """
        pass

    @abstractmethod
    def send_account_invite_email(
        self,
        email: str,
        username: str,
        set_password_link: str,
        inviter_name: str | None = None,
    ) -> None:
        """
        Email an admin-created user a single-use link to set their own password.

        Used by: UserUseCase.invite_user

        No password is ever generated or emailed — the invitee sets their own,
        and completing the form also activates the account.
        """
        pass

    @abstractmethod
    def send_password_reset_email(self, email: str, username: str, reset_link: str) -> None:
        """
        Send a password reset email.

        Used by: AuthUserUseCase.request_password_reset
        """
        pass

    @abstractmethod
    def send_activation_email(self, email: str, username: str, activation_link: str) -> None:
        """
        Send an account activation email.

        Used by: AuthUserUseCase (registration flow)
        """
        pass
