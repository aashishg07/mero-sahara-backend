import logging

from django.conf import settings
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from activity_log.services.activity_logger import create_log
from common.utils.client_ip import get_client_ip, is_ip_allowlisted
from user.db.repository.auth_repo import AuthRepo, PasswordResetTokenRepo
from user.domain.entity.auth_user_entity import LoginCredentials
from user.domain.error.errors import (
    InvalidCredentialsException,
    InvalidPasswordCredentialsException,
    PasswordRequiredException,
    UserInactiveException,
    UsernameEmailRequiredException,
    # Specific login exceptions (will be converted to generic)
    UserNotFoundByIdentifierException,
)
from user.domain.usecase.auth_user_usecase import AuthUserUseCase
from user.services.notifications import CeleryNotificationService

logger = logging.getLogger(__name__)


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    Delegates login logic to AuthUserUseCase following Clean Architecture.
    """

    def validate(self, attrs):
        # Get the login identifier (could be email or username)
        login_identifier = attrs.get("username", "").strip()
        password = attrs.get("password", "")

        if not login_identifier:
            raise UsernameEmailRequiredException()

        if not password:
            raise PasswordRequiredException()

        # Create login credentials entity
        try:
            credentials = LoginCredentials(identifier=login_identifier, password=password)
        except ValueError:
            raise InvalidCredentialsException()

        # Wire dependencies
        auth_repo = AuthRepo()
        auth_usecase = AuthUserUseCase(
            auth_repository=auth_repo,
            token_repository=PasswordResetTokenRepo(),
            notification_service=CeleryNotificationService(),
            base_reset_url=settings.RESET_PASSWORD_URL,
            send_emails=settings.SEND_EMAILS,
        )

        # Execute login and convert specific exceptions to generic (prevent user enumeration)
        try:
            tokens_data, _, _, user = auth_usecase.login(credentials=credentials, use_cookie=False)

            # Superuser IP restriction — same generic-error, server-logged
            # shape as AuthViewSet.cookie_login. `request` is present in
            # context because TokenObtainPairView always passes it via DRF's
            # get_serializer_context().
            request = self.context.get("request")
            if user and user.is_superuser and request is not None:
                client_ip = get_client_ip(request)
                if not is_ip_allowlisted(client_ip):
                    logger.warning(
                        "Superuser login rejected from disallowed IP",
                        extra={"user_id": user.id, "ip": client_ip},
                    )
                    raise InvalidCredentialsException()

            if user:
                create_log(
                    user=user,
                    action="login_user",
                    current_data={
                        "id": user.id,
                        "username": user.username,
                        "email": user.email,
                    },
                )
            return tokens_data
        except (UserNotFoundByIdentifierException, InvalidPasswordCredentialsException):
            # Security: Don't reveal whether username/email exists or password is wrong
            raise InvalidCredentialsException()
        except UserInactiveException:
            # Let this one through - user knows their account exists
            raise
