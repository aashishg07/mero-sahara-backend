import logging

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail

from . import channels
from .models import DeviceToken, Notification

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def deliver_notification(self, notification_id, channel_flags, data):
    notification = Notification.objects.select_related("recipient__account").get(pk=notification_id)
    user = notification.recipient
    if channel_flags.get("push") and self.request.retries == 0:
        # Per device: a dead token is switched off, other failures are logged —
        # never retry the whole task (that would re-send email/SMS too).
        payload = {
            **(data or {}),
            "notification_id": notification.pk,
            "notification_type": notification.notification_type,
            "related_object_type": notification.related_object_type or "",
            "related_object_id": notification.related_object_id or "",
        }
        for dt in DeviceToken.objects.filter(user=user, is_active=True):
            try:
                channels.send_push(dt.token, notification.title, notification.message, payload)
            except channels.InvalidPushToken:
                DeviceToken.objects.filter(pk=dt.pk).update(is_active=False)
            except Exception:  # noqa: BLE001
                logger.exception("push delivery failed for device %s", dt.pk)
    try:
        if channel_flags.get("email") and settings.SEND_EMAILS and user.email:
            send_mail(
                notification.title,
                notification.message,
                settings.DEFAULT_FROM_EMAIL,
                [user.email],
                fail_silently=False,
            )
        phone = getattr(getattr(user, "account", None), "phone_number", None)
        if channel_flags.get("sms") and phone:
            channels.send_sms(phone, f"{notification.title}: {notification.message}")
    except Exception as exc:  # noqa: BLE001
        logger.exception("notification delivery failed")
        raise self.retry(exc=exc) from exc


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def send_email_task(self, subject, body, to):
    if not settings.SEND_EMAILS:
        return
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [to], fail_silently=False)
    except Exception as exc:  # noqa: BLE001
        raise self.retry(exc=exc) from exc


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def send_sms_task(self, to, body):
    try:
        channels.send_sms(to, body)
    except Exception as exc:  # noqa: BLE001
        raise self.retry(exc=exc) from exc
