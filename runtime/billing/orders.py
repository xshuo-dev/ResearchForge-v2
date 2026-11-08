"""Plan orders and webhook-driven state changes (P6-05, P6-07, P6-08).

An order is the only path from "a user clicked upgrade" to "credits exist". The path
is deliberately: create (draft) -> checkout (pending) -> provider webhook (paid or
failed) -> credits granted exactly once.

Two mechanisms carry that "exactly once":

* `order_event` has `UNIQUE (order_id, dedupe_key)`, so a redelivered webhook is
  detected by the database, not by a Python `if`.
* the credit grant uses the deterministic key `order:<id>:grant`, so even if a state
  change were applied twice the ledger would refuse the second row.

Transitions are validated against a table, and the order row is locked with
`SELECT ... FOR UPDATE` so two concurrent webhooks serialise instead of racing.
"""

from __future__ import annotations

import json

from ..cloud.store import Database, execute, fetch_all, fetch_one, new_id
from .ledger import CreditLedger
from .plans import PlanCatalog
from .pricing import PricingRegistry


class OrderError(RuntimeError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


class OrderNotFound(OrderError):
    def __init__(self, order_id: str):
        super().__init__(f"order {order_id!r} does not exist", status=404)


#: Which target states each current state may move to. Anything else is a 409.
TRANSITIONS = {
    "draft": {"pending", "cancelled"},
    "pending": {"paid", "failed", "cancelled"},
    "failed": {"pending"},
    "paid": {"refunded"},
    "refunded": set(),
    "cancelled": set(),
}

PAID_KIND = "payment.succeeded"
FAILED_KIND = "payment.failed"
REFUND_KIND = "payment.refunded"
KIND_TARGET = {PAID_KIND: "paid", FAILED_KIND: "failed", REFUND_KIND: "refunded"}


class OrderService:
    def __init__(
        self,
        db: Database,
        *,
        plans: PlanCatalog,
        ledger: CreditLedger,
        pricing: PricingRegistry | None = None,
    ):
        self.db = db
        self.plans = plans
        self.ledger = ledger
        self.pricing = pricing

    # -- creation -------------------------------------------------------
    def create(
        self,
        *,
        workspace_id: str,
        plan_id: str,
        idempotency_key: str,
        provider: str = "sandbox",
    ) -> dict:
        if not idempotency_key:
            raise OrderError("an idempotency key is required to create an order")
        plan = self.plans.get(plan_id)
        with self.db.begin() as conn:
            existing = fetch_one(
                conn,
                "SELECT * FROM plan_order WHERE workspace_id = :w AND idempotency_key = :k",
                {"w": workspace_id, "k": idempotency_key},
            )
            if existing is not None:
                return {**_describe(existing), "duplicate": True}
            order_id = new_id()
            execute(
                conn,
                "INSERT INTO plan_order (id, workspace_id, plan_id, amount_cents, currency, state, "
                "provider, idempotency_key) VALUES (:i, :w, :p, :a, :c, 'draft', :pr, :k)",
                {
                    "i": order_id,
                    "w": workspace_id,
                    "p": plan.id,
                    "a": plan.monthly_cents,
                    "c": "USD",
                    "pr": provider,
                    "k": idempotency_key,
                },
            )
            row = fetch_one(conn, "SELECT * FROM plan_order WHERE id = :i", {"i": order_id})
        return {**_describe(row), "duplicate": False}

    # -- reads ----------------------------------------------------------
    def get(self, *, workspace_id: str, order_id: str) -> dict:
        with self.db.read() as conn:
            row = fetch_one(conn, "SELECT * FROM plan_order WHERE id = :i", {"i": order_id})
            if row is None:
                raise OrderNotFound(order_id)
            if str(row["workspace_id"]) != str(workspace_id):
                # Same answer as a missing row: whether an order exists elsewhere is
                # not something a caller may probe for.
                raise OrderNotFound(order_id)
            events = fetch_all(
                conn,
                "SELECT kind, dedupe_key, created_at FROM order_event WHERE order_id = :i ORDER BY id",
                {"i": order_id},
            )
        described = _describe(row)
        described["events"] = [
            {"kind": str(event["kind"]), "dedupeKey": str(event["dedupe_key"]), "at": event["created_at"].isoformat()}
            for event in events
        ]
        return described

    def list(self, *, workspace_id: str, limit: int = 50) -> list[dict]:
        with self.db.read() as conn:
            rows = fetch_all(
                conn,
                "SELECT * FROM plan_order WHERE workspace_id = :w ORDER BY created_at DESC LIMIT :l",
                {"w": workspace_id, "l": max(1, min(200, limit))},
            )
        return [_describe(row) for row in rows]

    def workspace_for(self, order_id: str) -> str:
        """Used by the provider webhook, which knows the order id but not the tenant."""

        with self.db.read() as conn:
            row = fetch_one(conn, "SELECT workspace_id FROM plan_order WHERE id = :i", {"i": order_id})
        if row is None:
            raise OrderNotFound(order_id)
        return str(row["workspace_id"])

    # -- transitions ----------------------------------------------------
    def mark_pending(self, *, workspace_id: str, order_id: str, provider_ref: str | None = None) -> dict:
        return self._move(
            workspace_id=workspace_id,
            order_id=order_id,
            target="pending",
            kind="checkout.opened",
            dedupe_key=f"checkout:{provider_ref or 'none'}",
            provider_ref=provider_ref,
        )

    def apply_event(
        self,
        *,
        workspace_id: str,
        order_id: str,
        kind: str,
        event_id: str,
        payload: dict | None = None,
    ) -> dict:
        target = KIND_TARGET.get(kind)
        if target is None:
            raise OrderError(f"unsupported webhook kind {kind!r}")
        if not event_id:
            raise OrderError("a webhook needs its provider event id to be replay-safe")
        return self._move(
            workspace_id=workspace_id,
            order_id=order_id,
            target=target,
            kind=kind,
            dedupe_key=f"provider:{event_id}",
            payload=payload,
        )

    def cancel(self, *, workspace_id: str, order_id: str) -> dict:
        return self._move(
            workspace_id=workspace_id,
            order_id=order_id,
            target="cancelled",
            kind="order.cancelled",
            dedupe_key="operator:cancel",
        )

    def _move(
        self,
        *,
        workspace_id: str,
        order_id: str,
        target: str,
        kind: str,
        dedupe_key: str,
        provider_ref: str | None = None,
        payload: dict | None = None,
    ) -> dict:
        with self.db.begin() as conn:
            row = fetch_one(conn, "SELECT * FROM plan_order WHERE id = :i FOR UPDATE", {"i": order_id})
            if row is None or str(row["workspace_id"]) != str(workspace_id):
                raise OrderNotFound(order_id)
            inserted = fetch_one(
                conn,
                "INSERT INTO order_event (order_id, kind, payload, dedupe_key) "
                "VALUES (:i, :k, CAST(:p AS jsonb), :d) ON CONFLICT (order_id, dedupe_key) DO NOTHING RETURNING id",
                {"i": order_id, "k": kind, "p": json.dumps(payload or {}, sort_keys=True), "d": dedupe_key},
            )
            if inserted is None:
                # A redelivered webhook. The state change already happened; the side
                # effects are keyed by order id, so re-running them is safe and heals
                # a crash that died between the update and the grant.
                described_dup = {**_describe(row), "duplicate": True, "applied": False}
                if str(row["state"]) == "paid":
                    described_dup["granted"] = self._grant(
                        order_id=order_id,
                        workspace_id=workspace_id,
                        plan=self.plans.get(str(row["plan_id"])),
                    )
                return described_dup
            state = str(row["state"])
            if target == state:
                execute(
                    conn,
                    "UPDATE plan_order SET updated_at = now() WHERE id = :i",
                    {"i": order_id},
                )
                return {**_describe(row), "duplicate": False, "applied": False, "reason": "already in this state"}
            if target not in TRANSITIONS.get(state, set()):
                raise OrderError(f"cannot move order from {state} to {target}", status=409)
            execute(
                conn,
                "UPDATE plan_order SET state = :s, provider_ref = COALESCE(:r, provider_ref), "
                "updated_at = now() WHERE id = :i",
                {"i": order_id, "s": target, "r": provider_ref},
            )
            plan = self.plans.get(str(row["plan_id"]))
            fresh = fetch_one(conn, "SELECT * FROM plan_order WHERE id = :i", {"i": order_id})
        described = _describe(fresh)
        described["duplicate"] = False
        described["applied"] = True
        if target == "paid":
            described["granted"] = self._grant(order_id=order_id, workspace_id=workspace_id, plan=plan)
        if target == "refunded":
            described["revoked"] = self._revoke(order_id=order_id, workspace_id=workspace_id, plan=plan)
        return described

    # -- side effects ---------------------------------------------------
    def _grant(self, *, order_id: str, workspace_id: str, plan) -> dict:
        subscription = self.plans.apply(workspace_id=workspace_id, plan_id=plan.id, months=1)
        credit = self.ledger.grant(
            workspace_id=workspace_id,
            credits=plan.monthly_credits,
            reason=f"plan {plan.id} purchase",
            idempotency_key=f"order:{order_id}:grant",
        )
        return {"credits": credit["delta"], "applied": credit["applied"], "plan": subscription["plan"]}

    def _revoke(self, *, order_id: str, workspace_id: str, plan) -> dict:
        """A refund takes the credits back and returns the workspace to the free plan.

        The subscription is only reverted when it still points at the plan this order
        paid for: refunding an old order must not cancel a newer, still valid purchase.
        Credits already spent are not clawed back twice - the ledger row is the record.
        """

        entry = self.ledger.record(
            workspace_id=workspace_id,
            delta=-plan.monthly_credits,
            reason=f"refund of order {order_id}",
            idempotency_key=f"order:{order_id}:revoke",
            allow_overdraft=True,
        )
        subscription = self.plans.current(workspace_id=workspace_id)
        current_plan = subscription["plan"]["planId"]
        reverted = None
        unchanged = None
        if current_plan == plan.id:
            reverted = self.plans.apply(workspace_id=workspace_id, plan_id="free", months=1)["plan"]
        else:
            unchanged = (
                f"the workspace is on plan {current_plan!r}, not the refunded {plan.id!r};"
                " the subscription was left alone"
            )
        return {
            "credits": entry["delta"],
            "applied": entry["applied"],
            "plan": reverted,
            "reason": unchanged or "credits already spent are not clawed back twice",
        }


def _describe(row) -> dict:
    return {
        "orderId": str(row["id"]),
        "workspaceId": str(row["workspace_id"]),
        "planId": str(row["plan_id"]),
        "amountCents": int(row["amount_cents"]),
        "currency": str(row["currency"]),
        "state": str(row["state"]),
        "provider": str(row["provider"]),
        "providerRef": None if row["provider_ref"] is None else str(row["provider_ref"]),
        "idempotencyKey": str(row["idempotency_key"]),
        "createdAt": row["created_at"].isoformat(),
        "updatedAt": row["updated_at"].isoformat(),
    }
