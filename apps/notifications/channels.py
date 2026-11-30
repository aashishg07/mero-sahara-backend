"""Delivery backends for SMS, push and email.

The SMS gateway and the FCM credentials are deployment decisions the SRS has not
made, so delivery is pluggable via settings:

  SMS_BACKEND  = "console" (default; logs) | "locmem" (tests; collects in `outbox`)
                 | dotted path to a class with `send(to, body)`
  PUSH_BACKEND = same, with `send(token, title, body, data)`; "fcm" sends through
                 Firebase Cloud Messaging (HTTP v1) using FCM_CREDENTIALS_FILE

A real gateway is a ~15 line class; nothing else changes.
"""

import logging

from django.conf import settings
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)

sms_outbox: list[dict] = []
push_outbox: list[dict] = []


class ConsoleSMS:
    def send(self, to, body):
        # Deliberately logs the body: in dev this is how an OTP is read.
        logger.warning("SMS to %s: %s", to, body)


class LocmemSMS:
    def send(self, to, body):
        sms_outbox.append({"to": to, "body": body})


class ConsolePush:
    def send(self, token, title, body, data=None):
        logger.info("PUSH to %s…: %s - %s", token[:8], title, body)


class LocmemPush:
    def send(self, token, title, body, data=None):
        push_outbox.append({"token": token, "title": title, "body": body, "data": data or {}})


class InvalidPushToken(Exception):
    """The device token is no longer valid (app uninstalled, token rotated)."""


class FCMPush:
    """Firebase Cloud Messaging HTTP v1. Credentials: a service-account JSON
    (settings.FCM_CREDENTIALS_FILE). Access tokens are cached and refreshed."""

    _credentials = None
    _project_id = None

    @classmethod
    def _session(cls):
        from google.auth.transport.requests import AuthorizedSession
        from google.oauth2 import service_account

        if cls._credentials is None:
            path = settings.FCM_CREDENTIALS_FILE
            cls._credentials = service_account.Credentials.from_service_account_file(
                path, scopes=["https://www.googleapis.com/auth/firebase.messaging"]
            )
            cls._project_id = cls._credentials.project_id
        return AuthorizedSession(cls._credentials)

    def send(self, token, title, body, data=None):
        session = self._session()
        message = {
            "token": token,
            "notification": {"title": title, "body": body},
            # FCM data values must be strings.
            "data": {k: "" if v is None else str(v) for k, v in (data or {}).items()},
            "android": {
                "priority": "high",
                "notification": {"channel_id": "mero_sahara_alerts", "sound": "default"},
            },
        }
        r = session.post(
            f"https://fcm.googleapis.com/v1/projects/{self._project_id}/messages:send",
            json={"message": message},
            timeout=10,
        )
        if r.status_code == 200:
            return
        detail = r.text[:300]
        if (
            r.status_code == 404
            or "UNREGISTERED" in detail
            or (r.status_code == 400 and "registration token" in detail.lower())
        ):
            raise InvalidPushToken(detail)
        raise RuntimeError(f"FCM {r.status_code}: {detail}")


_ALIASES = {
    "sms": {"console": ConsoleSMS, "locmem": LocmemSMS},
    "push": {"console": ConsolePush, "locmem": LocmemPush, "fcm": FCMPush},
}


def _backend(kind: str):
    name = getattr(settings, f"{kind.upper()}_BACKEND", "console")
    cls = _ALIASES[kind].get(name) or import_string(name)
    return cls()


def send_sms(to: str, body: str) -> None:
    _backend("sms").send(to, body)


def send_push(token: str, title: str, body: str, data: dict | None = None) -> None:
    _backend("push").send(token, title, body, data)
