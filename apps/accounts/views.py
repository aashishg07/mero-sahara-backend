from rest_framework import viewsets
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.throttling import AnonRateThrottle

from common.drf import paginate
from common.utils import APIResponse

from . import usecases
from .models import DeviceSession
from .serializers import (
    AccountSerializer,
    DeactivateSerializer,
    DeviceSessionSerializer,
    LoginSerializer,
    OTPSendSerializer,
    OTPVerifySerializer,
    ParentActivationSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    ProfileUpdateSerializer,
    RefreshSerializer,
    RegisterSerializer,
)


class AccountAuthThrottle(AnonRateThrottle):
    scope = "auth_anon"


def _session_payload(user, tokens):
    payload = {"user": AccountSerializer(user.account).data, **tokens}
    assistant = getattr(user, "assistant", None)
    if assistant is not None:
        from apps.assistants.tags import tag_list

        payload["assistant"] = {
            "id": assistant.pk,
            "verification_status": assistant.verification_status,
            "qualifications": assistant.qualifications,
            "years_of_experience": assistant.years_of_experience,
            "specialties": assistant.specialties,
            "specialty_tags": tag_list(assistant.specialties),
        }
    return payload


class PublicAuthViewSet(viewsets.ViewSet):
    """Unauthenticated entry points for the Flutter apps."""

    permission_classes = [AllowAny]
    throttle_classes = [AccountAuthThrottle]
    authentication_classes: list = []

    def signup(self, request):
        """POST /api/v1/auth/signup/ — customer or assistant self-registration."""
        s = RegisterSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user = usecases.register_account(**s.validated_data)
        tokens = usecases.issue_tokens(user, request)
        return APIResponse.created(
            _session_payload(user, tokens), message="Account created. A verification code was sent."
        )

    def login(self, request):
        """POST /api/v1/auth/login/ — identifier (email/phone) + password."""
        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        user, tokens = usecases.login_password(
            request, d["identifier"], d["password"], d["device_name"], d["platform"]
        )
        return APIResponse.success(_session_payload(user, tokens))

    def otp_send(self, request):
        """POST /api/v1/auth/otp/send/ — always 200 (no account enumeration)."""
        s = OTPSendSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.send_otp(s.validated_data["identifier"], s.validated_data["purpose"])
        return APIResponse.success(message="If the account exists, a code has been sent.")

    def otp_verify(self, request):
        """POST /api/v1/auth/otp/verify/ — purpose=login returns tokens; verify marks verified."""
        s = OTPVerifySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if d["purpose"] == "login":
            user, tokens = usecases.login_otp(
                request, d["identifier"], d["code"], d["device_name"], d["platform"]
            )
            return APIResponse.success(_session_payload(user, tokens))
        if d["purpose"] == "password_reset":
            return APIResponse.bad_request("Use /auth/password/reset/confirm/ for password reset")
        user = usecases.verify_otp(d["identifier"], d["purpose"], d["code"])
        return APIResponse.success(AccountSerializer(user.account).data, message="Verified")

    def password_reset(self, request):
        s = PasswordResetRequestSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.send_otp(s.validated_data["identifier"], "password_reset")
        return APIResponse.success(message="If the account exists, a reset code has been sent.")

    def password_reset_confirm(self, request):
        s = PasswordResetConfirmSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.reset_password(**s.validated_data)
        return APIResponse.success(message="Password has been reset. Please log in.")

    def parent_activate(self, request):
        """POST /api/v1/auth/parent/activate/ — parent's first OTP login."""
        s = ParentActivationSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user, tokens = usecases.activate_parent_account(request, **s.validated_data)
        return APIResponse.success(_session_payload(user, tokens))


class AccountViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    def me(self, request):
        """GET/PATCH /api/v1/auth/me/"""
        if request.method == "PATCH":
            s = ProfileUpdateSerializer(data=request.data)
            s.is_valid(raise_exception=True)
            d = s.validated_data
            profile = usecases.update_profile(
                request.user,
                full_name=d.get("full_name"),
                preferred_language=d.get("preferred_language"),
                email=d.get("email"),
                timezone_name=d.get("timezone"),
            )
            return APIResponse.updated(AccountSerializer(profile).data)
        return APIResponse.retrieve(AccountSerializer(request.user.account).data)

    def logout(self, request):
        """POST /api/v1/auth/session/logout/ — blacklists the refresh token."""
        s = RefreshSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.logout(s.validated_data["refresh"])
        return APIResponse.success(message="Logged out")

    def change_password(self, request):
        s = PasswordChangeSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.change_password(request.user, **s.validated_data)
        return APIResponse.success(message="Password changed")

    def deactivate(self, request):
        """POST /api/v1/auth/deactivate/ — requires the current password."""
        s = DeactivateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        usecases.deactivate_account(request.user, s.validated_data["password"])
        return APIResponse.success(message="Account deactivated")

    def sessions(self, request):
        """GET /api/v1/auth/sessions/"""
        qs = DeviceSession.objects.filter(user=request.user, revoked_at__isnull=True)
        return APIResponse.list(paginate(request, qs, DeviceSessionSerializer))

    def revoke_session(self, request, pk=None):
        """DELETE /api/v1/auth/sessions/{id}/"""
        usecases.revoke_session(request.user, pk)
        return APIResponse.deleted("Session revoked")
