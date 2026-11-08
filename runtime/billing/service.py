"""Billing façade (P6-01..P6-08).

One object the HTTP layer talks to, so routes never juggle six collaborators and the
sequence "order paid -> subscription applied -> credits granted" lives in one place
(`OrderService._move`) instead of in a request handler.
"""

from __future__ import annotations

import hashlib
import hmac
import json

from ..cloud.store import Database
from .ledger import CreditLedger
from .orders import OrderError, OrderService
from .payments import SANDBOX_PROVIDER, SandboxProvider
from .plans import PlanCatalog
from .pricing import PricingRegistry
from .usage import UsageAccounting

#: Domain separation for the sandbox signing key, derived from the master key so an
#: operator has one secret to hold and no second one to forget.
SANDBOX_KEY_CONTEXT = b"researchforge-billing-sandbox"


class BillingService:
    def __init__(self, db: Database, *, master_key: bytes, sandbox_secret: bytes | None = None):
        self.db = db
        self.plans = PlanCatalog(db)
        self.ledger = CreditLedger(db)
        self.pricing = PricingRegistry(db)
        self.usage = UsageAccounting(db, pricing=self.pricing, ledger=self.ledger)
        self.orders = OrderService(db, plans=self.plans, ledger=self.ledger, pricing=self.pricing)
        self.payments = SandboxProvider(sandbox_secret or derive_sandbox_secret(master_key))

    def bootstrap(self) -> dict:
        """Seed the plan catalogue; safe to call on every start."""

        return self.plans.seed()

    def overview(self, *, workspace_id: str) -> dict:
        return {
            "subscription": self.plans.current(workspace_id=workspace_id),
            "credits": self.ledger.balance(workspace_id=workspace_id),
            "usage": self.usage.snapshot(workspace_id=workspace_id),
            "provider": SANDBOX_PROVIDER,
            "sandbox": True,
        }

    def checkout(self, *, workspace_id: str, order_id: str) -> dict:
        order = self.orders.get(workspace_id=workspace_id, order_id=order_id)
        session = self.payments.create_checkout(
            order_id=order["orderId"], amount_cents=order["amountCents"], currency=order["currency"]
        )
        self.orders.mark_pending(workspace_id=workspace_id, order_id=order_id, provider_ref=session["sessionId"])
        return {"order": self.orders.get(workspace_id=workspace_id, order_id=order_id), "checkout": session}

    def webhook(self, *, body: bytes, headers: dict) -> dict:
        """Verify, deduplicate and apply one provider callback."""

        self.payments.verify(body, headers)
        payload = _decode(body)
        order_id = str(payload.get("orderId", "")).strip()
        kind = str(payload.get("kind", "")).strip()
        event_id = str(payload.get("eventId", "")).strip()
        if not order_id or not kind or not event_id:
            raise OrderError("the webhook must carry orderId, kind and eventId")
        workspace_id = self.orders.workspace_for(order_id)
        return self.orders.apply_event(
            workspace_id=workspace_id,
            order_id=order_id,
            kind=kind,
            event_id=event_id,
            payload={"provider": SANDBOX_PROVIDER, "kind": kind},
        )


def derive_sandbox_secret(master_key: bytes) -> bytes:
    return hmac.new(bytes(master_key), SANDBOX_KEY_CONTEXT, hashlib.sha256).digest()


def _decode(body: bytes) -> dict:
    try:
        parsed = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise OrderError(f"the webhook body is not JSON: {exc}") from None
    if not isinstance(parsed, dict):
        raise OrderError("the webhook body must be a JSON object")
    return parsed
