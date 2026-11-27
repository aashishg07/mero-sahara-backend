"""
Template-level guarantees shared by every transactional email.

test_password_reset_email.py covers one message end-to-end. This file covers
the properties the *shell* is responsible for — escaping, branding, and the
footer year — for all three emails at once, because a regression in
templates/email/base.html breaks them together.
"""

import pytest
from django.core import mail
from django.utils import timezone

from common.utils.email_context import get_email_branding_context
from user.tasks.email import (
    send_account_activation_email,
    send_account_invite_email,
    send_password_reset_email,
)

LINK = "http://localhost:8000/api/v1/auth/email-verification/MQ/tok-en/"


def _send_all(username):
    """Fire one of each email for `username`; return the sent messages."""
    send_account_activation_email.apply(
        kwargs={
            "email": "target@example.com",
            "username": username,
            "activation_link": LINK,
        }
    )
    send_password_reset_email.apply(
        kwargs={
            "email": "target@example.com",
            "username": username,
            "reset_link": LINK,
        }
    )
    send_account_invite_email.apply(
        kwargs={
            "email": "target@example.com",
            "username": username,
            "set_password_link": LINK,
            "inviter_name": "Some Admin",
        }
    )
    return list(mail.outbox)


@pytest.fixture(autouse=True)
def _locmem(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"


@pytest.mark.django_db
def test_username_is_escaped_in_html():
    """
    Regression: base.html opened with {% autoescape off %}, which disabled
    escaping for the whole template *including* every child block. A username
    is attacker-chosen and lands in the greeting of all three emails, so the
    tag turned account email into an HTML/script injection sink for any mail
    client that renders it. Nothing in these templates needs raw HTML — the
    only markup is written by us, in the templates themselves.
    """
    hostile = '<script>alert("xss")</script>'

    for sent in _send_all(hostile):
        html_body = sent.alternatives[0][0]
        assert hostile not in html_body, f"unescaped username in {sent.subject}"
        assert "&lt;script&gt;" in html_body, f"username missing from {sent.subject}"


@pytest.mark.django_db
def test_every_email_has_a_plain_text_part_carrying_the_link(settings):
    """
    Both parts must be real templates. Deriving text from HTML with
    strip_tags() silently drops every URL (see test_password_reset_email.py).
    """
    for sent in _send_all("plainreader"):
        assert sent.body.strip(), f"empty text part in {sent.subject}"
        assert len(sent.alternatives) == 1, f"missing HTML part in {sent.subject}"
        assert LINK in sent.body, f"link missing from text part of {sent.subject}"
        assert LINK in sent.alternatives[0][0], f"link missing from HTML of {sent.subject}"


@pytest.mark.django_db
def test_branding_and_footer_year_render():
    """
    Branding is DB-driven (the SiteInfo singleton, see
    common/utils/email_context.py) so a runtime PATCH /site-info/ is reflected
    in the next email sent — assert against that, not settings.APP_NAME/
    ORG_NAME, which are only one-time bootstrap values for the seed migration.
    `current_year` is supplied explicitly by get_email_branding_context: these
    templates render through render_to_string() with a plain dict, so no
    context processors run and the footers' original {{ now|date:"Y" }}
    resolved to an empty string.
    """
    branding = get_email_branding_context()
    year = str(timezone.now().year)

    for sent in _send_all("branded"):
        html_body = sent.alternatives[0][0]
        assert branding["app_name"] in html_body
        assert branding["org_name"] in html_body
        assert year in html_body, f"footer year missing from {sent.subject}"
        assert branding["app_name"] in sent.body
