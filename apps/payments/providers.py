"""Payment provider adapters.

The commercial provider (eSewa / Khalti / Fonepay / bank / international) is an
open decision (SRS §15). The rest of the system talks only to this interface, so
choosing one means adding a class here and listing its key in PAYMENT_PROVIDERS.

Contract every adapter must honour:
  * initiate()  — prepare the payment, return data the *client* needs to pay.
  * verify()    — ask the PROVIDER (server-to-server) for the truth. This is the
                  only thing that can mark a payment succeeded.
  * parse_webhook() — authenticate a callback (signature) and extract which
                  payment it concerns. A callback never carries authority on its
                  own: the handler follows up with verify().
"""

import hashlib
import hmac
import json
from dataclasses import dataclass, field

from django.conf import settings

from common.exceptions import (
    BadRequestException,
    InvalidInputException,
    ServiceUnavailableException,
    UnauthorizedException,
)


@dataclass
class VerifyResult:
    status: str  # "succeeded" | "failed" | "pending"
    transaction_id: str = ""
    amount: str | None = None
    reason: str = ""
    raw: dict = field(default_factory=dict)


@dataclass
class WebhookData:
    event_id: str
    provider_reference: str
    payload: dict


class BaseProvider:
    key = ""
    label = ""
    methods: tuple = ()
    manual = False  # True: an administrator confirms (no gateway)

    def initiate(self, payment) -> dict:
        raise NotImplementedError

    def verify(self, payment) -> VerifyResult:
        raise NotImplementedError

    def parse_webhook(self, headers, raw_body: bytes) -> WebhookData:
        raise BadRequestException("This provider does not send webhooks")


class BankTransferProvider(BaseProvider):
    key, label, manual = "bank_transfer", "Bank transfer", True
    methods = ("bank_transfer",)

    def initiate(self, payment):
        return {
            "type": "manual",
            "reference": payment.provider_reference,
            "instructions": getattr(
                settings,
                "BANK_TRANSFER_INSTRUCTIONS",
                "Transfer the amount and quote the reference. Support will confirm your payment.",
            ),
        }

    def verify(self, payment):
        # No gateway to ask; an administrator confirms against the bank statement.
        return VerifyResult(status="pending")


class MockProvider(BaseProvider):
    """Development/test gateway. Never enable in production.

    Its "server-side truth" is `settings.MOCK_PAYMENT_OUTCOME`, standing in for
    the provider's own lookup API. Callbacks are HMAC-signed with
    PAYMENT_WEBHOOK_SECRET.
    """

    key, label = "mock", "Mock gateway (dev only)"
    methods = ("mock",)

    def initiate(self, payment):
        return {
            "type": "redirect",
            "url": f"https://mock-gateway.invalid/pay/{payment.provider_reference}",
        }

    def verify(self, payment):
        outcome = getattr(settings, "MOCK_PAYMENT_OUTCOME", "succeeded")
        return VerifyResult(
            status=outcome,
            transaction_id=f"MOCK-{payment.provider_reference[:12]}"
            if outcome == "succeeded"
            else "",
            amount=str(payment.amount),
            raw={"outcome": outcome},
        )

    def parse_webhook(self, headers, raw_body):
        secret = (settings.PAYMENT_WEBHOOK_SECRET or "").encode()
        if not secret:
            raise ServiceUnavailableException("Webhook secret is not configured")
        signature = headers.get("X-Signature", "")
        expected = hmac.new(secret, raw_body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise UnauthorizedException("Invalid webhook signature")
        try:
            payload = json.loads(raw_body)
            return WebhookData(
                event_id=str(payload["event_id"]),
                provider_reference=str(payload["reference"]),
                payload=payload,
            )
        except (ValueError, KeyError, TypeError):
            raise InvalidInputException("Malformed webhook body") from None


_REGISTRY = {cls.key: cls for cls in (BankTransferProvider, MockProvider)}


def enabled_providers() -> list[str]:
    return [k for k in settings.PAYMENT_PROVIDERS if k in _REGISTRY]


def get_provider(key: str) -> BaseProvider:
    if key not in enabled_providers():
        raise InvalidInputException(f"Payment provider '{key}' is not available")
    return _REGISTRY[key]()
