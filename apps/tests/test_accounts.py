import pytest
from django.urls import reverse

from apps.accounts.models import AccountProfile, OTPCode
from apps.notifications import channels

pytestmark = pytest.mark.django_db


def _code():
    return channels.sms_outbox[-1]["body"].split("code is ")[1][:6]


def test_signup_sends_otp_and_verifies_phone(anon, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        r = anon.post(
            reverse("auth-signup"),
            {
                "user_type": "customer",
                "full_name": "Asha",
                "phone_number": "9801234567",
                "password": "Str0ngPass!9",
            },
            format="json",
        )
    assert r.status_code == 201, r.data
    assert r.data["user"]["phone_number"] == "+9779801234567"
    assert r.data["access"]
    code = _code()
    r = anon.post(
        reverse("auth-otp-verify"),
        {"identifier": "+9779801234567", "code": code, "purpose": "verify"},
        format="json",
    )
    assert r.status_code == 200
    assert AccountProfile.objects.get(phone_number="+9779801234567").is_phone_verified


def test_signup_rejects_parent_and_admin_types(anon):
    for t in ("parent", "admin"):
        r = anon.post(
            reverse("auth-signup"),
            {"user_type": t, "full_name": "x", "email": "x@y.com", "password": "Str0ngPass!9"},
            format="json",
        )
        assert r.status_code == 400


def test_international_phone_accepted_duplicate_rejected(anon):
    payload = {
        "user_type": "customer",
        "full_name": "Ram",
        "phone_number": "+14155550123",
        "password": "Str0ngPass!9",
    }
    assert anon.post(reverse("auth-signup"), payload, format="json").status_code == 201
    assert anon.post(reverse("auth-signup"), payload, format="json").status_code == 409


def test_login_by_phone_and_email(anon, make_user):
    u = make_user(email="a@b.com", phone="+9779800000001")
    for ident in ("a@b.com", "+9779800000001", "9800000001"):
        r = anon.post(
            reverse("auth-login"), {"identifier": ident, "password": "Passw0rd!x"}, format="json"
        )
        assert r.status_code == 200, (ident, r.data)
    bad = anon.post(
        reverse("auth-login"), {"identifier": "a@b.com", "password": "nope"}, format="json"
    )
    assert bad.status_code == 401
    assert u.account.user_type == "customer"


def test_otp_wrong_code_is_counted_and_locks(anon, make_user, django_capture_on_commit_callbacks):
    make_user(phone="+9779800000002", verified=False)
    with django_capture_on_commit_callbacks(execute=True):
        anon.post(
            reverse("auth-otp-send"),
            {"identifier": "+9779800000002", "purpose": "login"},
            format="json",
        )
    good = _code()
    for _ in range(5):
        r = anon.post(
            reverse("auth-otp-verify"),
            {"identifier": "+9779800000002", "code": "000000", "purpose": "login"},
            format="json",
        )
        assert r.status_code == 401
    # attempts exhausted: even the right code is now refused
    r = anon.post(
        reverse("auth-otp-verify"),
        {"identifier": "+9779800000002", "code": good, "purpose": "login"},
        format="json",
    )
    assert r.status_code == 401
    assert OTPCode.objects.get().attempts == 5


def test_otp_send_does_not_reveal_unknown_accounts(anon):
    r = anon.post(
        reverse("auth-otp-send"),
        {"identifier": "+9779899999999", "purpose": "login"},
        format="json",
    )
    assert r.status_code == 200
    assert not channels.sms_outbox


def test_otp_login_returns_tokens_and_code_is_single_use(
    anon, make_user, django_capture_on_commit_callbacks
):
    make_user(phone="+9779800000003", verified=False)
    with django_capture_on_commit_callbacks(execute=True):
        anon.post(
            reverse("auth-otp-send"),
            {"identifier": "+9779800000003", "purpose": "login"},
            format="json",
        )
    code = _code()
    body = {"identifier": "+9779800000003", "code": code, "purpose": "login"}
    r = anon.post(reverse("auth-otp-verify"), body, format="json")
    assert r.status_code == 200 and r.data["access"]
    assert anon.post(reverse("auth-otp-verify"), body, format="json").status_code == 401


def test_password_reset_flow_revokes_sessions(anon, make_user, django_capture_on_commit_callbacks):
    make_user(email="r@x.com", phone="+9779800000004")
    login = anon.post(
        reverse("auth-login"), {"identifier": "r@x.com", "password": "Passw0rd!x"}, format="json"
    ).data
    with django_capture_on_commit_callbacks(execute=True):
        anon.post(reverse("auth-password-reset"), {"identifier": "+9779800000004"}, format="json")
    r = anon.post(
        reverse("auth-password-reset-confirm"),
        {"identifier": "+9779800000004", "code": _code(), "new_password": "NewStr0ng!pass"},
        format="json",
    )
    assert r.status_code == 200
    assert (
        anon.post(
            reverse("auth-login"),
            {"identifier": "r@x.com", "password": "Passw0rd!x"},
            format="json",
        ).status_code
        == 401
    )
    assert (
        anon.post(
            reverse("auth-login"),
            {"identifier": "r@x.com", "password": "NewStr0ng!pass"},
            format="json",
        ).status_code
        == 200
    )
    # the pre-reset refresh token no longer works
    r = anon.post("/api/v1/auth/token/refresh/", {"refresh": login["refresh"]}, format="json")
    assert r.status_code in (400, 401)


def test_sessions_listed_and_revoked(anon, make_user, client_for):
    make_user(email="s@x.com")
    login = anon.post(
        reverse("auth-login"),
        {"identifier": "s@x.com", "password": "Passw0rd!x", "device_name": "Pixel"},
        format="json",
    ).data
    from django.contrib.auth import get_user_model

    c = client_for(get_user_model().objects.get(email="s@x.com"))
    sessions = c.get(reverse("auth-sessions")).data["results"]
    assert sessions[0]["device_name"] == "Pixel"
    assert c.delete(
        reverse("auth-session-revoke", kwargs={"pk": sessions[0]["id"]})
    ).status_code in (200, 204)
    assert anon.post(
        "/api/v1/auth/token/refresh/", {"refresh": login["refresh"]}, format="json"
    ).status_code in (400, 401)


def test_deactivate_requires_password(make_user, client_for):
    u = make_user()
    c = client_for(u)
    assert (
        c.post(reverse("auth-deactivate"), {"password": "wrong"}, format="json").status_code == 401
    )
    assert (
        c.post(reverse("auth-deactivate"), {"password": "Passw0rd!x"}, format="json").status_code
        == 200
    )
    u.refresh_from_db()
    assert not u.is_active


def test_me_requires_auth_and_lists_staff_permissions(anon, staff_user, client_for):
    assert anon.get(reverse("auth-me")).status_code == 401
    s = staff_user("view_dashboard")
    data = client_for(s).get(reverse("auth-me")).data
    assert data["permissions"] == ["view_dashboard"]
