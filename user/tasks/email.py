"""
Transactional email tasks.

Branding context comes from ``common.utils.get_email_branding_context``
(reads the SiteInfo DB singleton) — do not re-read settings.APP_NAME/etc.
inline here, or the subject line and the template body can disagree about
the current branding.

Templates live in ``templates/email/`` and all extend ``email/base.html``,
which owns the per-project look. Each has a hand-written ``.txt`` sibling —
see ``_send_branded_email`` for why.
"""

import logging

from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from common.utils import get_email_branding_context

logger = logging.getLogger(__name__)


def _send_branded_email(subject_template: str, template_base: str, to: str, context: dict) -> None:
    """
    Render `email/{template_base}.{txt,html}` with branding + `context`, send both.

    `template_base` is the name without an extension, e.g. "account_activation".
    `subject_template` is a str.format() template with an `{app_name}`
    placeholder — e.g. "Activate your {app_name} account" — resolved against
    the same full_context built here, NOT a second independent
    settings.APP_NAME read. That second read is exactly what would make a
    runtime PATCH /site-info/ rename show up in the email body but not its
    subject line.

    The plain-text part is a real template, not `strip_tags(html)`. Deriving it
    by stripping tags silently destroyed every link: `<a href="...">Reset
    Password</a>` collapsed to the words "Reset Password" with the URL gone,
    so anyone reading mail as plain text received an email with no way to act
    on it. Keeping a `.txt` sibling per email costs a few lines and makes the
    text part genuinely usable.
    """
    full_context = {**get_email_branding_context(), **context}
    text_body = render_to_string(f"email/{template_base}.txt", full_context)
    html_body = render_to_string(f"email/{template_base}.html", full_context)

    message = EmailMultiAlternatives(
        subject=subject_template.format(app_name=full_context["app_name"]),
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[to],
    )
    message.attach_alternative(html_body, "text/html")
    message.send(fail_silently=False)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_account_activation_email(self, email, username, activation_link):
    """
    Email an account activation link. Retries on transient SMTP failure.

    Never log `activation_link` — it carries a live token, same as the
    password-reset link.
    """
    try:
        _send_branded_email(
            subject_template="Activate your {app_name} account",
            template_base="account_activation",
            to=email,
            context={
                "user_title": username,
                "email": email,
                "activation_link": activation_link,
            },
        )
    except Exception as exc:
        logger.warning("Activation email failed for user=%s, retrying", username)
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_password_reset_email(self, email, username, reset_link):
    """Email a password reset link. Never log `reset_link` — it holds a token."""
    try:
        _send_branded_email(
            subject_template="Reset your {app_name} password",
            template_base="password_reset",
            to=email,
            context={
                "user": username,
                "reset_link": reset_link,
                "expiry_minutes": settings.PASSWORD_RESET_EXPIRY_MINUTES,
            },
        )
    except Exception as exc:
        logger.warning("Password reset email failed for user=%s, retrying", username)
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_account_invite_email(self, email, username, set_password_link, inviter_name=None):
    """
    Email an admin-created user a one-time link to set their own password.

    Deliberately carries no password. An emailed password sits in the
    recipient's mailbox indefinitely — searchable, synced across devices, and
    still valid if that mailbox is ever breached — and in practice most people
    never change it. A single-use link means nobody but the account owner ever
    knows the credential, including the administrator who created the account.

    Never log `set_password_link` — it holds a live token.
    """
    try:
        _send_branded_email(
            subject_template="Your {app_name} account is ready",
            template_base="account_invite",
            to=email,
            context={
                "user_title": username,
                "username": username,
                "set_password_link": set_password_link,
                "inviter_name": inviter_name,
                "expiry_minutes": settings.PASSWORD_RESET_EXPIRY_MINUTES,
            },
        )
    except Exception as exc:
        logger.warning("Invite email failed for user=%s, retrying", username)
        raise self.retry(exc=exc)
