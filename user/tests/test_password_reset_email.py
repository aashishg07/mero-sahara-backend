"""
Sanity check for the part of forgot-password that user/tests/test_auth_apis.py
deliberately doesn't cover: the email actually being sent. That file forces
SEND_EMAILS=False (autouse fixture) so it only exercises the token/DB side —
nothing in the existing suite ever asserted on email content or that the
usecase actually triggers it. change_password sends no email at all today
(confirmed by reading auth_user_usecase.py — no notification_service call in
that method), so there's nothing to test there.
"""

from unittest.mock import Mock

import pytest
from django.core import mail

from common.utils.email_context import get_email_branding_context
from user.domain.usecase.auth_user_usecase import AuthUserUseCase
from user.tasks.email import send_password_reset_email


@pytest.mark.django_db
def test_send_password_reset_email_task_sends_real_email(settings):
    """
    Task-level: run send_password_reset_email synchronously (.apply(), per
    rules/testing.md's Celery-task convention) against Django's in-memory
    email backend and check the actual message content.
    """
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    branding = get_email_branding_context()

    result = send_password_reset_email.apply(
        kwargs={
            "email": "reset-target@example.com",
            "username": "reset-target",
            "reset_link": "http://localhost:3030/reset-password/abc123/def456/",
        }
    )
    assert result.successful()

    assert len(mail.outbox) == 1
    sent = mail.outbox[0]
    assert sent.subject == f"Reset your {branding['app_name']} password"
    assert sent.to == ["reset-target@example.com"]

    link = "http://localhost:3030/reset-password/abc123/def456/"
    html_body = sent.alternatives[0][0]
    assert link in html_body

    # Regression: the plain-text part used to be derived with
    # strip_tags(html_message), which threw away every <a href="...">, keeping
    # the link *text* ("Reset Password") but not the URL. Anyone reading mail
    # as plain text got an email with no way to act on it. Each email now has
    # a hand-written .txt sibling, so the URL survives in both parts.
    assert link in sent.body

    # Branding is DB-driven (the SiteInfo singleton), not settings.APP_NAME/
    # ORG_NAME — see common/utils/email_context.py.
    assert branding["app_name"] in html_body
    assert branding["org_name"] in sent.body


def test_request_password_reset_triggers_notification_when_send_emails_true():
    """
    Usecase-level: with a mocked repo/notification_service (per
    rules/testing.md's "Domain Unit Tests" pattern), confirm
    request_password_reset actually calls send_password_reset_email — this is
    the one thing test_auth_apis.py's SEND_EMAILS=False fixture never
    exercises.
    """
    mock_auth_repo = Mock()
    mock_auth_repo.find_by_identifier.return_value = Mock(
        id=1, email="reset-target@example.com", username="reset-target"
    )

    mock_token_repo = Mock()
    mock_token_repo.generate_reset_token.return_value = "sometoken"
    mock_token_repo.encode_uid.return_value = "encodeduid"

    mock_notification_service = Mock()

    usecase = AuthUserUseCase(
        auth_repository=mock_auth_repo,
        token_repository=mock_token_repo,
        notification_service=mock_notification_service,
        base_reset_url="http://localhost:3030/reset-password",
        send_emails=True,
    )

    usecase.request_password_reset("reset-target@example.com")

    mock_notification_service.send_password_reset_email.assert_called_once_with(
        email="reset-target@example.com",
        username="reset-target",
        reset_link="http://localhost:3030/reset-password/encodeduid/sometoken/",
    )


def test_request_password_reset_skips_notification_when_send_emails_false():
    """Mirror check: send_emails=False must not call the notification service at all."""
    mock_auth_repo = Mock()
    mock_auth_repo.find_by_identifier.return_value = Mock(
        id=1, email="reset-target@example.com", username="reset-target"
    )
    mock_token_repo = Mock()
    mock_token_repo.generate_reset_token.return_value = "sometoken"
    mock_token_repo.encode_uid.return_value = "encodeduid"
    mock_notification_service = Mock()

    usecase = AuthUserUseCase(
        auth_repository=mock_auth_repo,
        token_repository=mock_token_repo,
        notification_service=mock_notification_service,
        base_reset_url="http://localhost:3030/reset-password",
        send_emails=False,
    )

    usecase.request_password_reset("reset-target@example.com")

    mock_notification_service.send_password_reset_email.assert_not_called()


@pytest.mark.parametrize(
    "setting_name",
    ["RESET_PASSWORD_URL", "SET_PASSWORD_URL", "FRONTEND_URL"],
)
def test_frontend_base_urls_carry_no_trailing_slash(settings, setting_name):
    """
    Regression: the link builders do f"{base}/{uid}/{token}/", so a trailing
    slash in .env yields "/reset-password//<uid>/<token>/". React Router reads
    the double slash as an empty path segment, the route fails to match, and
    the user gets a 404 instead of the form — every emailed reset link dead.

    The shipped .env had exactly that trailing slash. The suite stayed green
    because the usecase tests pass a hand-written clean base URL and the e2e
    specs construct the URL themselves instead of reading the email, so
    nothing ever exercised the real settings value. Normalising in
    config/settings.py is what this asserts; keep the check on the setting
    rather than on any one call site.
    """
    value = getattr(settings, setting_name)
    assert value == value.rstrip("/"), f"{setting_name} must not end in '/': {value!r}"
    assert "//" not in value.split("://", 1)[-1], f"{setting_name} has a double slash: {value!r}"
