"""Authentication use cases: registration, OTP, login, password reset, sessions."""

import hashlib
import hmac
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework_simplejwt.tokens import RefreshToken

from apps.audit import services as audit
from apps.notifications.tasks import send_email_task, send_sms_task
from common.exceptions import (
    AccountInactiveException,
    BadRequestException,
    ConflictException,
    InvalidCredentialsException,
    InvalidInputException,
    ObjectNotFoundException,
)

from .models import AccountProfile, DeviceSession, OTPCode
from .phone import normalize_phone

User = get_user_model()

SELF_SERVICE_TYPES = {AccountProfile.UserType.CUSTOMER, AccountProfile.UserType.ASSISTANT}
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _cfg(name, default):
    return getattr(settings, name, default)


# --------------------------------------------------------------------------- identity
def classify_identifier(identifier: str) -> tuple[str, str]:
    """('email'|'phone', normalized value)."""
    identifier = (identifier or "").strip()
    if not identifier:
        raise InvalidInputException("identifier is required")
    if "@" in identifier:
        if not _EMAIL.match(identifier):
            raise InvalidInputException("Invalid email address")
        return "email", identifier.lower()
    return "phone", normalize_phone(identifier)


def find_user(identifier: str):
    kind, value = classify_identifier(identifier)
    if kind == "email":
        return User.objects.filter(email__iexact=value).select_related("account").first()
    return User.objects.filter(account__phone_number=value).select_related("account").first()


def _validate_password(password, user=None):
    try:
        validate_password(password, user)
    except DjangoValidationError as exc:
        raise InvalidInputException(" ".join(exc.messages)) from None


def _unique_username(base: str) -> str:
    return f"{base}-{secrets.token_hex(4)}"[:150]


# --------------------------------------------------------------------------- registration
@transaction.atomic
def register_account(
    *,
    user_type,
    full_name,
    password,
    email=None,
    phone_number=None,
    preferred_language="en",
    qualifications="",
    years_of_experience=None,
    specialties="",
    **extra,
):
    if user_type not in SELF_SERVICE_TYPES:
        raise InvalidInputException("user_type must be 'customer' or 'assistant'")
    email = (email or "").strip().lower() or None
    if email and not _EMAIL.match(email):
        raise InvalidInputException("Invalid email address")
    phone = normalize_phone(phone_number) if phone_number else None
    if not email and not phone:
        raise InvalidInputException("Provide an email address or a phone number")
    _validate_password(password)

    if email and User.objects.filter(email__iexact=email).exists():
        raise ConflictException("An account with this email already exists")
    if phone and AccountProfile.objects.filter(phone_number=phone).exists():
        raise ConflictException("An account with this phone number already exists")

    try:
        user = User.objects.create_user(
            username=_unique_username((email or phone).split("@")[0].lstrip("+")),
            email=email or "",
            password=password,
        )
        profile = AccountProfile.objects.create(
            user=user,
            user_type=user_type,
            full_name=full_name.strip(),
            phone_number=phone,
            preferred_language=preferred_language,
        )
    except IntegrityError:
        raise ConflictException("An account with these details already exists") from None
    audit.record(user, "account.registered", profile, new={"user_type": user_type})
    if user_type == AccountProfile.UserType.ASSISTANT:
        # The assistant profile is created at signup, with the qualifications and
        # specialty tags that later route service requests to the right people.
        from apps.assistants.models import Assistant
        from apps.assistants.tags import normalize_tags

        Assistant.objects.create(
            user=user,
            qualifications=(qualifications or "").strip(),
            years_of_experience=years_of_experience,
            specialties=normalize_tags(specialties),
        )
    # Verification codes go to the phone when there is one, else the email.
    if phone:
        send_otp(phone, OTPCode.Purpose.VERIFY)
    else:
        send_otp(email, OTPCode.Purpose.VERIFY)
    return user


# --------------------------------------------------------------------------- OTP
def _hash_code(target: str, purpose: str, code: str) -> str:
    key = settings.SECRET_KEY.encode()
    return hmac.new(key, f"{target}|{purpose}|{code}".encode(), hashlib.sha256).hexdigest()


def send_otp(identifier: str, purpose: str) -> None:
    """Create and deliver a code. Silent when the identifier is unknown for
    login/reset so the endpoint cannot be used to enumerate accounts."""
    if purpose not in OTPCode.Purpose.values:
        raise InvalidInputException("Invalid purpose")
    kind, target = classify_identifier(identifier)
    if find_user(target) is None:
        return

    now = timezone.now()
    cooldown = _cfg("OTP_RESEND_COOLDOWN_SECONDS", 60)
    recent = OTPCode.objects.filter(target=target, purpose=purpose).order_by("-created_at").first()
    if recent and (now - recent.created_at).total_seconds() < cooldown:
        raise BadRequestException("Please wait before requesting another code")
    daily = OTPCode.objects.filter(target=target, created_at__gte=now - timedelta(days=1)).count()
    if daily >= _cfg("OTP_MAX_PER_DAY", 10):
        raise BadRequestException("Too many codes requested. Try again tomorrow.")

    code = f"{secrets.randbelow(10**6):06d}"
    OTPCode.objects.create(
        target=target,
        channel=OTPCode.Channel.EMAIL if kind == "email" else OTPCode.Channel.SMS,
        purpose=purpose,
        code_hash=_hash_code(target, purpose, code),
        expires_at=now + timedelta(seconds=_cfg("OTP_TTL_SECONDS", 300)),
    )
    body = f"Your Mero Sahara code is {code}. It expires in {_cfg('OTP_TTL_SECONDS', 300) // 60} minutes."
    if kind == "email":
        transaction.on_commit(lambda: send_email_task.delay("Your Mero Sahara code", body, target))
    else:
        transaction.on_commit(lambda: send_sms_task.delay(target, body))


def check_otp(identifier: str, purpose: str, code: str):
    """Consume a valid code. Returns (user, kind). Every failure raises the same
    generic error, and wrong guesses are counted.

    Not wrapped in an outer atomic block on purpose: the failed-attempt counter
    must be committed even though we then raise.
    """
    kind, target = classify_identifier(identifier)
    now = timezone.now()
    ok = False
    with transaction.atomic():
        otp = (
            OTPCode.objects.select_for_update(of=("self",))
            .filter(target=target, purpose=purpose, consumed_at__isnull=True)
            .order_by("-created_at")
            .first()
        )
        if otp is not None and otp.expires_at >= now and otp.attempts < _cfg("OTP_MAX_ATTEMPTS", 5):
            if hmac.compare_digest(
                otp.code_hash, _hash_code(target, purpose, (code or "").strip())
            ):
                otp.consumed_at = now
                otp.save(update_fields=["consumed_at"])
                ok = True
            else:
                OTPCode.objects.filter(pk=otp.pk).update(attempts=otp.attempts + 1)
    user = find_user(target) if ok else None
    if user is None:
        raise InvalidCredentialsException("Invalid or expired code")
    return user, kind


def verify_otp(identifier, purpose, code):
    """Verify a code and apply its effect. Returns the user."""
    user, kind = check_otp(identifier, purpose, code)
    if purpose in (OTPCode.Purpose.VERIFY, OTPCode.Purpose.LOGIN):
        field = "is_email_verified" if kind == "email" else "is_phone_verified"
        AccountProfile.objects.filter(user=user).update(**{field: True})
    return user


# --------------------------------------------------------------------------- tokens / sessions
def issue_tokens(user, request=None, device_name="", platform="") -> dict:
    if not user.is_active:
        raise AccountInactiveException("This account is deactivated")
    if not hasattr(user, "account"):
        # A framework user (e.g. a template superuser) with no Mero Sahara profile.
        raise AccountInactiveException("This login is not a Mero Sahara account")
    refresh = RefreshToken.for_user(user)
    ip = ua = None
    if request is not None:
        from common.utils.client_ip import get_client_ip

        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")[:300]
    DeviceSession.objects.create(
        user=user,
        jti=str(refresh["jti"]),
        device_name=device_name[:150],
        platform=platform[:30],
        ip_address=ip,
        user_agent=ua or "",
    )
    User.objects.filter(pk=user.pk).update(last_login=timezone.now())
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


def login_password(request, identifier, password, device_name="", platform=""):
    user = find_user(identifier)
    if user is None or not user.check_password(password):
        raise InvalidCredentialsException("Invalid credentials")
    return user, issue_tokens(user, request, device_name, platform)


def login_otp(request, identifier, code, device_name="", platform=""):
    user = verify_otp(identifier, OTPCode.Purpose.LOGIN, code)
    return user, issue_tokens(user, request, device_name, platform)


def logout(refresh_token: str):
    from rest_framework_simplejwt.exceptions import TokenError

    try:
        token = RefreshToken(refresh_token)
        jti = str(token["jti"])
        token.blacklist()
    except TokenError:
        raise InvalidInputException("Invalid refresh token") from None
    DeviceSession.objects.filter(jti=jti, revoked_at__isnull=True).update(revoked_at=timezone.now())


def revoke_session(user, session_id) -> None:
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

    session = DeviceSession.objects.filter(user=user, pk=session_id).first()
    if session is None:
        raise ObjectNotFoundException("Session not found")
    outstanding = OutstandingToken.objects.filter(jti=session.jti).first()
    if outstanding:
        BlacklistedToken.objects.get_or_create(token=outstanding)
    if session.revoked_at is None:
        session.revoked_at = timezone.now()
        session.save(update_fields=["revoked_at"])


# --------------------------------------------------------------------------- password
def reset_password(identifier, code, new_password):
    user, _kind = check_otp(identifier, OTPCode.Purpose.PASSWORD_RESET, code)
    with transaction.atomic():
        _validate_password(new_password, user)
        user.set_password(new_password)
        user.save(update_fields=["password"])
        _revoke_all_sessions(user)
        audit.record(user, "account.password_reset", ("User", user.pk))
    return user


def _revoke_all_sessions(user):
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

    for tok in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=tok)
    DeviceSession.objects.filter(user=user, revoked_at__isnull=True).update(
        revoked_at=timezone.now()
    )


@transaction.atomic
def change_password(user, old_password, new_password):
    if not user.check_password(old_password):
        raise InvalidCredentialsException("Current password is incorrect")
    _validate_password(new_password, user)
    user.set_password(new_password)
    user.save(update_fields=["password"])
    audit.record(user, "account.password_changed", ("User", user.pk))


@transaction.atomic
def deactivate_account(user, password):
    if not user.check_password(password):
        raise InvalidCredentialsException("Password is incorrect")
    user.is_active = False
    user.save(update_fields=["is_active"])
    AccountProfile.objects.filter(user=user).update(deactivated_at=timezone.now())
    _revoke_all_sessions(user)
    audit.record(user, "account.deactivated", ("User", user.pk))


@transaction.atomic
def update_profile(
    user, *, full_name=None, preferred_language=None, email=None, timezone_name=None
):
    profile = user.account
    if full_name is not None:
        profile.full_name = full_name.strip()
    if preferred_language is not None:
        profile.preferred_language = preferred_language
    if timezone_name is not None:
        profile.timezone = timezone_name
    if email is not None and email.lower() != user.email.lower():
        email = email.strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
            raise ConflictException("This email is already in use")
        user.email = email
        user.save(update_fields=["email"])
        profile.is_email_verified = False
        send_otp(email, OTPCode.Purpose.VERIFY)
    profile.save()
    return profile


def activate_parent_account(request, identifier, code, password=None):
    """First login of a parent account created by a family member.

    The family member registered the parent's phone number; the parent proves
    possession of it with an OTP, optionally sets a password, and is signed in.
    """
    user = verify_otp(identifier, OTPCode.Purpose.LOGIN, code)
    if password:
        _validate_password(password, user)
        user.set_password(password)
        user.save(update_fields=["password"])
    return user, issue_tokens(user, request)
