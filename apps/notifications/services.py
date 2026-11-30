"""notify(): the one entry point other apps use to tell a user something."""

import logging

from django.conf import settings
from django.db import transaction

from . import types
from .models import Notification, NotificationPreference

logger = logging.getLogger(__name__)


def _channels_for(user, notification_type) -> dict:
    if notification_type in types.ESSENTIAL:
        return {"push": True, "email": True, "sms": False}
    pref = NotificationPreference.objects.filter(
        user=user, notification_type=notification_type
    ).first()
    if pref is None:
        return {"push": True, "email": True, "sms": False}
    return {"push": pref.push_enabled, "email": pref.email_enabled, "sms": pref.sms_enabled}


def notify(user, notification_type, title, message, related=None, data=None, sms=False):
    """Create the in-app notification and queue push/email/SMS after commit.

    Never raises into the business transaction: a failed notification must not
    roll back an approval or a payment.
    """
    from .tasks import deliver_notification

    try:
        related_type, related_id = ("", "")
        if related is not None:
            related_type, related_id = related.__class__.__name__, str(related.pk)
        # A savepoint, so a failure here cannot poison the caller's transaction.
        with transaction.atomic():
            notification = Notification.objects.create(
                recipient=user,
                title=title[:200],
                message=message,
                notification_type=notification_type,
                related_object_type=related_type,
                related_object_id=related_id,
            )
        channels = _channels_for(user, notification_type)
        if sms and notification_type in types.ESSENTIAL:
            channels["sms"] = True
        transaction.on_commit(
            lambda: deliver_notification.delay(notification.pk, channels, data or {})
        )
        return notification
    except Exception:  # noqa: BLE001 - see docstring
        logger.exception(
            "notify() failed for user %s type %s", getattr(user, "pk", None), notification_type
        )
        return None


def notify_many(users, *args, **kwargs):
    for user in users:
        notify(user, *args, **kwargs)


def notify_staff(permission_code, notification_type, title, message, related=None):
    """Notify every active admin holding `accounts.<permission_code>`."""
    from django.contrib.auth import get_user_model
    from django.db.models import Q

    User = get_user_model()
    users = (
        User.objects.filter(is_active=True, account__user_type="admin")
        .filter(
            Q(is_superuser=True)
            | Q(
                groups__permissions__codename=permission_code,
                groups__permissions__content_type__app_label="accounts",
            )
        )
        .distinct()
    )
    notify_many(users, notification_type, title, message, related=related)


def email_enabled() -> bool:
    return settings.SEND_EMAILS
