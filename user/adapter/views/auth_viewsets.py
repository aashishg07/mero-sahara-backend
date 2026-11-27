"""
Authentication ViewSet - HTTP Adapter Layer

Handles HTTP requests/responses for authentication operations.
Follows Clean Architecture: HTTP → UseCase → Repository → Database
"""

import logging

from django.conf import settings
from django.http import HttpResponse
from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

# DRF SimpleJWT imports
from rest_framework_simplejwt.tokens import RefreshToken, TokenError
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from activity_log.services.activity_logger import create_log

# Common utilities
from common.exceptions import UnauthorizedException
from common.utils.client_ip import get_client_ip, is_ip_allowlisted
from common.utils.responses import APIResponse

# Infrastructure layer imports
from user.adapter.serializers.auth_serializers import CustomTokenObtainPairSerializer
from user.db.repository.auth_repo import AuthRepo, PasswordResetTokenRepo, TokenServiceRepo
from user.domain.entity.auth_user_entity import (
    LoginCredentials,
    PasswordChangeData,
    PasswordResetData,
)
from user.domain.error.errors import (
    # Messages
    EmailSentMessage,
    InvalidCredentialsException,
    InvalidPasswordCredentialsException,
    # Login exceptions (convert to generic for security)
    UserNotFoundByIdentifierException,
)

# Domain layer imports
from user.domain.usecase.auth_user_usecase import AuthUserUseCase, TokenUseCase
from user.services.notifications import CeleryNotificationService

logger = logging.getLogger(__name__)


def _reject_superuser_off_allowlist(request, refresh_token: str) -> None:
    """
    Shared by both refresh endpoints (CookieTokenRefreshView below, and
    HardenedTokenRefreshView for the stock token/refresh/ route). Reads the
    user straight off the refresh token's own claims — cheap, no extra DB
    round trip beyond the single is_superuser lookup — so a stolen refresh
    token cannot mint a fresh access token from off the allowlisted network.

    No-op for a malformed/expired token: TokenUseCase.refresh_access_token
    (or the stock view's own validation) rejects it right after this call
    anyway, with its own proper error — this function only needs to catch
    the case where the token IS valid and belongs to an off-network superuser.
    """
    if not refresh_token:
        return
    try:
        user_id = RefreshToken(refresh_token).get("user_id")
    except TokenError:
        return
    if user_id is None:
        return

    from django.contrib.auth import get_user_model

    is_superuser = get_user_model().objects.filter(id=user_id, is_superuser=True).exists()
    if is_superuser and not is_ip_allowlisted(get_client_ip(request)):
        logger.warning(
            "Superuser token refresh rejected from disallowed IP",
            extra={"user_id": user_id, "ip": get_client_ip(request)},
        )
        raise UnauthorizedException("Invalid token")


class AuthAnonRateThrottle(AnonRateThrottle):
    scope = "auth_anon"


class CustomTokenObtainPairView(TokenObtainPairView):
    """
    Standard DRF SimpleJWT token endpoint.

    Takes user credentials and returns JWT token pair.
    """

    serializer_class = CustomTokenObtainPairSerializer
    throttle_classes = [AuthAnonRateThrottle]


class AuthViewSet(viewsets.ViewSet):
    """
    Authentication ViewSet following Clean Architecture.

    All methods follow the pattern:
    1. ADAPTER: Parse HTTP request → Domain entity
    2. DOMAIN: Execute business logic via use case (dependencies injected in __init__)
    3. ADAPTER: Convert result → HTTP response (using APIResponse and exception handler)
    """

    permission_classes = [AllowAny]  # Public endpoints (login, register, password reset)
    throttle_classes = [AuthAnonRateThrottle]

    # change_password is the one action here that is NOT public.
    #
    # It cannot rely on `@action(permission_classes=[IsAuthenticated])`: those
    # initkwargs are applied by a *router* when it builds the route from
    # get_extra_actions(), and this viewset is routed by hand-written path()
    # entries in user/adapter/urls/auth_urls.py (auth endpoints are verb paths,
    # exempt from the router rule — see .claude/rules/api.md). Under a manual
    # `as_view({"post": "change_password"})` the initkwargs are ignored and the
    # class-level AllowAny wins, which would leave the endpoint open.
    #
    # This used to be enforced by an `if not request.user.is_authenticated:
    # raise NotAuthenticated()` inside the method — correct, but easy to read as
    # redundant given the decorator right above it, and one deletion away from a
    # publicly writable password-change endpoint. get_permissions() is the same
    # mechanism UserViewSet and SiteInfoViewSet already use, and it produces the
    # same 401 body as every other protected endpoint.
    def get_permissions(self):
        if self.action == "change_password":
            return [IsAuthenticated()]
        return super().get_permissions()

    def __init__(self, *args, **kwargs):
        """Initialize use case with dependencies (Dependency Injection)"""
        super().__init__(*args, **kwargs)

        # Initialize AuthUserUseCase once for all methods
        self.auth_usecase = AuthUserUseCase(
            auth_repository=AuthRepo(),
            token_repository=PasswordResetTokenRepo(),
            notification_service=CeleryNotificationService(),
            base_reset_url=settings.RESET_PASSWORD_URL,
            send_emails=settings.SEND_EMAILS,
        )

    @action(detail=False, methods=["get"])
    def email_verification(self, request, uidb64, token):
        """
        Verify user email via activation link.

        Input: uidb64 and token in URL path
        Response: HTML redirect to login page or error message
        """
        # DOMAIN: Execute activation (dependencies injected in __init__)
        success = self.auth_usecase.activate_user(uidb64, token)

        # ADAPTER: Return redirect response
        if success:
            from django.shortcuts import redirect

            return redirect(settings.LOGIN_URL)
        else:
            return HttpResponse("Activation link is invalid!")

    @swagger_auto_schema(
        operation_description="Login user using identifier (username/email) and password. Return tokens in cookie.",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                "identifier": openapi.Schema(
                    type=openapi.TYPE_STRING, description="Username or Email"
                ),
                "password": openapi.Schema(type=openapi.TYPE_STRING, description="Password"),
            },
            required=["identifier", "password"],
        ),
    )
    @action(detail=False, methods=["post"])
    def cookie_login(self, request):
        """
        Login user with cookie-based authentication.

        Input: {identifier (username or email), password}
        Response: User data with tokens set in HTTP-only cookies (200)
        Note: Tokens are stored in secure cookies, not in response body
        Exceptions: Raised exceptions are handled by custom_exception_handler
        """
        # 1. ADAPTER: Parse HTTP request → Domain entity
        # The entity raises domain exceptions (see user/domain/entity/
        # auth_user_entity.py), which custom_exception_handler renders. It must
        # never raise ValueError — that type is not matched by the handler and
        # would surface as a 500. See .claude/rules/exceptions.md.
        credentials = LoginCredentials(
            identifier=request.data.get("identifier", ""), password=request.data.get("password", "")
        )

        # 2. DOMAIN: Execute business logic (dependencies injected in __init__)
        # Convert specific exceptions to generic for security (prevent user enumeration)
        try:
            data, access_token, refresh_token, user = self.auth_usecase.login(
                credentials=credentials, use_cookie=True
            )
        except (UserNotFoundByIdentifierException, InvalidPasswordCredentialsException):
            # Convert to generic exception to prevent user enumeration
            raise InvalidCredentialsException()

        # Superuser IP restriction, enforced before tokens are ever set as
        # cookies. Generic error — same message as a bad password — so a
        # rejected superuser cannot tell the allowlist exists from the
        # response alone. See user/adapter/authentication/jwt_authentication.py
        # for the matching check on every subsequent authenticated request.
        if user and user.is_superuser and not is_ip_allowlisted(get_client_ip(request)):
            logger.warning(
                "Superuser login rejected from disallowed IP",
                extra={"user_id": user.id, "ip": get_client_ip(request)},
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

        # 3. ADAPTER: Set cookies and return HTTP response
        response = APIResponse.success(data)
        response.set_cookie(
            key=settings.ACCESS_TOKEN_COOKIE,
            value=access_token,
            httponly=settings.COOKIE_HTTPONLY,
            secure=settings.COOKIE_SECURE,
            samesite=settings.COOKIE_SAMESITE,
            max_age=settings.ACCESS_TOKEN_EXPIRE,
        )
        response.set_cookie(
            key=settings.REFRESH_TOKEN_COOKIE,
            value=refresh_token,
            httponly=settings.COOKIE_HTTPONLY,
            secure=settings.COOKIE_SECURE,
            samesite=settings.COOKIE_SAMESITE,
            max_age=settings.REFRESH_TOKEN_EXPIRE,
        )
        return response

    @swagger_auto_schema(
        operation_description="Request password reset email",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={"email": openapi.Schema(type=openapi.TYPE_STRING)},
            required=["email"],
        ),
    )
    def forgot_password(self, request):
        """
        Request password reset email.

        Input: {email}
        Response: Success message (200)
        Note: Always returns success to prevent email enumeration
        """
        # 1. ADAPTER: Extract email from request
        email = request.data.get("email", "")

        # 2. DOMAIN: Execute password reset request (dependencies injected in __init__)
        self.auth_usecase.request_password_reset(email)

        # Mask email to avoid PII in audit logs
        masked_email = email
        if email and "@" in email:
            local_part, _, domain = email.partition("@")
            masked_email = (
                f"{local_part[:2]}***@{domain}" if len(local_part) > 2 else f"***@{domain}"
            )

        create_log(
            user=request.user if request.user.is_authenticated else None,
            action="request_password_reset",
            message=f"Password reset requested for email: {masked_email}",
        )

        # 3. ADAPTER: Always return success (security: prevent email enumeration)
        return APIResponse.success(message=EmailSentMessage.default_message)

    @swagger_auto_schema(
        operation_description="Reset password using token from email",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                "new_password": openapi.Schema(type=openapi.TYPE_STRING),
                "confirm_password": openapi.Schema(type=openapi.TYPE_STRING),
            },
            required=["new_password", "confirm_password"],
        ),
    )
    def reset_password(self, request, uidb64=None, token=None):
        """
        Reset password using token from email.

        Input: {new_password, confirm_password} + uidb64 and token in URL
        Response: Success message (200)
        Note: Token is validated and expires after use
        Exceptions: Raised exceptions are handled by custom_exception_handler
        """
        # 1. ADAPTER: Parse HTTP request → Domain entity
        # The entity raises domain exceptions (see user/domain/entity/
        # auth_user_entity.py), which custom_exception_handler renders. It must
        # never raise ValueError — that type is not matched by the handler and
        # would surface as a 500. See .claude/rules/exceptions.md.
        reset_data = PasswordResetData(
            uid=uidb64 or "",
            token=token or "",
            new_password=request.data.get("new_password", ""),
            confirm_password=request.data.get("confirm_password", ""),
        )

        # 2. DOMAIN: Execute password reset (dependencies injected in __init__)
        # Exceptions (InvalidResetLinkException, ExpiredResetLinkException, WeakPasswordException)
        # are handled by the custom exception handler
        self.auth_usecase.reset_password(reset_data)

        create_log(
            user=request.user if request.user.is_authenticated else None,
            action="reset_password",
            message="Password reset successfully via token.",
        )

        # 3. ADAPTER: Return success response
        return APIResponse.success(message="Password has been reset successfully.")

    @swagger_auto_schema(
        operation_description="Change password for authenticated user",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                "old_password": openapi.Schema(type=openapi.TYPE_STRING),
                "new_password": openapi.Schema(type=openapi.TYPE_STRING),
                "confirm_password": openapi.Schema(type=openapi.TYPE_STRING),
            },
            required=["old_password", "new_password", "confirm_password"],
        ),
    )
    # No permission_classes= here: inert on this viewset's hand-written routes.
    # get_permissions() above is what protects this action.
    @action(detail=False, methods=["post"])
    def change_password(self, request):
        """
        Change password for authenticated user.

        Input: {old_password, new_password, confirm_password}
        Response: Success message (200)
        Requires: Authentication
        Exceptions: Raised exceptions are handled by custom_exception_handler
        """
        # 1. ADAPTER: Parse HTTP request → Domain entity
        # The entity raises domain exceptions (see user/domain/entity/
        # auth_user_entity.py), which custom_exception_handler renders. It must
        # never raise ValueError — that type is not matched by the handler and
        # would surface as a 500. See .claude/rules/exceptions.md.
        change_data = PasswordChangeData(
            user_id=request.user.id,
            old_password=request.data.get("old_password", ""),
            new_password=request.data.get("new_password", ""),
            confirm_password=request.data.get("confirm_password", ""),
        )

        # 2. DOMAIN: Execute password change (dependencies injected in __init__)
        # Exceptions (OldPasswordIncorrectException, WeakPasswordException)
        # are handled by the custom exception handler
        self.auth_usecase.change_password(change_data)

        create_log(
            user=request.user,
            action="change_password",
            message=f"Password changed successfully for user: {request.user.username}",
        )

        # 3. ADAPTER: Return success response
        return APIResponse.success(message="Password changed successfully.")


class LogoutView(APIView):
    """
    Logout endpoint - clears session and cookies.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        """
        Logout authenticated user.

        Input: None (uses auth token)
        Response: Success message with cleared cookies (200)
        Requires: Authentication

        Note: JWT logout is stateless - we just clear client-side cookies.
        For session-based auth, you would invalidate the session here.
        """
        # ADAPTER: Clear session and cookies
        request.session.flush()  # Clear Django session if used

        create_log(
            user=request.user,
            action="logout_user",
            message=f"User {request.user.username} logged out successfully.",
        )

        response = APIResponse.success(message="Successfully logged out.")
        response.delete_cookie("sessionid")
        response.delete_cookie(settings.ACCESS_TOKEN_COOKIE)
        response.delete_cookie(settings.REFRESH_TOKEN_COOKIE)
        return response


class HardenedTokenRefreshView(TokenRefreshView):
    """
    Stock SimpleJWT TokenRefreshView (token/refresh/, header-mode) with the
    same superuser IP restriction as CookieTokenRefreshView. The stock view
    has no hook for this, so it's overridden here rather than patched.
    """

    def post(self, request, *args, **kwargs):
        _reject_superuser_off_allowlist(request, request.data.get("refresh", ""))
        return super().post(request, *args, **kwargs)


class CookieTokenRefreshView(APIView):
    """
    Refresh JWT access token using refresh token from cookie.
    """

    permission_classes = [AllowAny]

    def __init__(self, *args, **kwargs):
        """Initialize use case with dependencies (Dependency Injection)"""
        super().__init__(*args, **kwargs)

        # Initialize TokenUseCase once
        self.token_usecase = TokenUseCase(token_service=TokenServiceRepo())

    def post(self, request):
        """
        Refresh access token.

        Input: Refresh token from cookie
        Response: New access token set in cookie
        Exceptions: Raised exceptions are handled by custom_exception_handler
        """
        # 1. ADAPTER: Extract refresh token from cookie
        refresh_token = request.COOKIES.get(settings.REFRESH_TOKEN_COOKIE, "")

        # Superuser IP restriction. The refresh token's own claims tell us
        # whether the requester is a superuser without a DB round trip;
        # matches _reject_superuser_off_allowlist below (token/refresh/'s
        # equivalent for the stock SimpleJWT view).
        _reject_superuser_off_allowlist(request, refresh_token)

        # 2. DOMAIN: Generate new access token (dependencies injected in __init__)
        # InvalidRefreshTokenException is handled by the custom exception handler
        new_access_token = self.token_usecase.refresh_access_token(refresh_token)

        # 3. ADAPTER: Set new access token in cookie
        response = APIResponse.success(message="Access token refreshed")
        response.set_cookie(
            key=settings.ACCESS_TOKEN_COOKIE,
            value=new_access_token,
            httponly=settings.COOKIE_HTTPONLY,
            secure=settings.COOKIE_SECURE,
            samesite=settings.COOKIE_SAMESITE,
            max_age=settings.ACCESS_TOKEN_EXPIRE,
        )
        return response
