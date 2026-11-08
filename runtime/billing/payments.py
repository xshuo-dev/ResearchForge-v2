"""Payment sandbox (P6-06).

There is no live payment path in this build and there must not be one. The provider
below is an in-process simulator: it mints a checkout reference, signs a webhook body
with HMAC-SHA256 and can be told to fail. Two rules are enforced in code rather than
in a comment:

1. `resolve_provider("live")` raises. A live key pasted into configuration fails at
   startup instead of silently charging somebody.
2. A webhook signature covers a timestamp, and the timestamp has a tolerance, so a
   captured body cannot be replayed a week later.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Callable

SANDBOX_PROVIDER = "sandbox"
#: Provider names that would move real money. Refused on purpose.
LIVE_PROVIDERS = frozenset({"stripe", "paypal", "alipay", "wechatpay", "live"})

SIGNATURE_HEADER = "x-rf-signature"
TIMESTAMP_HEADER = "x-rf-timestamp"
SIGNATURE_TOLERANCE_SECONDS = 300


class PaymentError(RuntimeError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


class LivePaymentsRefused(PaymentError):
    def __init__(self, provider: str):
        super().__init__(
            f"provider {provider!r} would take real payments; this build only ships the sandbox",
            status=500,
        )
        self.provider = provider


class WebhookSignatureError(PaymentError):
    def __init__(self, message: str = "webhook signature is not valid", *, status: int = 401):
        super().__init__(message, status=status)


def resolve_provider(name: str, *, secret: bytes) -> "SandboxProvider":
    if name in LIVE_PROVIDERS:
        raise LivePaymentsRefused(name)
    if name != SANDBOX_PROVIDER:
        raise PaymentError(f"unknown payment provider {name!r}", status=500)
    return SandboxProvider(secret)


class SandboxProvider:
    """Deterministic, offline stand-in for a hosted checkout."""

    name = SANDBOX_PROVIDER
    sandbox_only = True

    def __init__(self, secret: bytes, *, clock: Callable[[], float] | None = None):
        if len(secret) < 16:
            raise PaymentError("the sandbox signing secret must be at least 16 bytes", status=500)
        self._secret = bytes(secret)
        self._clock = clock or time.time

    # -- checkout -------------------------------------------------------
    def create_checkout(self, *, order_id: str, amount_cents: int, currency: str = "USD") -> dict:
        if amount_cents < 0:
            raise PaymentError("a negative amount is not an invoice")
        reference = _reference(order_id, amount_cents, currency, self._secret)
        return {
            "provider": self.name,
            "sandbox": True,
            "sessionId": reference,
            "url": f"sandbox://checkout/{reference}",
            "amountCents": int(amount_cents),
            "currency": currency,
            "instructions": "This URL does not charge anything; use POST /v1/billing/webhook to simulate the result.",
        }

    # -- webhooks -------------------------------------------------------
    def event_body(self, *, order_id: str, kind: str, event_id: str, **extra) -> bytes:
        payload = {"orderId": order_id, "eventId": event_id, "kind": kind}
        payload.update({key: value for key, value in extra.items() if value is not None})
        return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

    def sign(self, body: bytes, *, timestamp: int | None = None) -> dict:
        stamp = int(self._clock() if timestamp is None else timestamp)
        signature = hmac.new(self._secret, f"{stamp}.".encode("ascii") + body, hashlib.sha256).hexdigest()
        return {TIMESTAMP_HEADER: str(stamp), SIGNATURE_HEADER: f"v1={signature}"}

    def verify(self, body: bytes, headers: dict, *, now: float | None = None) -> None:
        stamp = str(headers.get(TIMESTAMP_HEADER, "")).strip()
        provided = str(headers.get(SIGNATURE_HEADER, "")).strip()
        if not stamp or not provided:
            raise WebhookSignatureError("webhook is missing its signature headers")
        try:
            issued = int(stamp)
        except ValueError:
            raise WebhookSignatureError("webhook timestamp is not a number") from None
        current = self._clock() if now is None else now
        if abs(current - issued) > SIGNATURE_TOLERANCE_SECONDS:
            raise WebhookSignatureError("webhook timestamp is outside the accepted window")
        expected = "v1=" + hmac.new(
            self._secret, f"{issued}.".encode("ascii") + body, hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(expected, provided):
            raise WebhookSignatureError()

    def succeed(self, *, order_id: str, event_id: str, **extra) -> tuple[bytes, dict]:
        body = self.event_body(order_id=order_id, kind="payment.succeeded", event_id=event_id, **extra)
        return body, self.sign(body)

    def fail(self, *, order_id: str, event_id: str, reason: str = "card declined") -> tuple[bytes, dict]:
        body = self.event_body(order_id=order_id, kind="payment.failed", event_id=event_id, reason=reason)
        return body, self.sign(body)


def _reference(order_id: str, amount_cents: int, currency: str, secret: bytes) -> str:
    digest = hmac.new(
        secret, f"{order_id}:{amount_cents}:{currency}".encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return f"sbx_{digest[:32]}"
