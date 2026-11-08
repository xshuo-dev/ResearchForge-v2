"""Usage accounting: reserve, settle, release (P6-03).

The lifecycle is deliberately strict::

    reserve(request_id) -> held  -->  settle(prompt, completion) -> settled
                                 \\->  release(reason)             -> released

A `request_id` can settle at most once, and a released hold can never settle. Both
rules exist because a retried webhook, a crashed worker or a duplicated callback are
the normal case, not the exception.
"""

from __future__ import annotations

from ..cloud.store import Database, execute, fetch_one, new_id
from .ledger import CreditLedger
from .pricing import PricingRegistry


class UsageError(RuntimeError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


class HoldNotFound(UsageError):
    def __init__(self, request_id: str):
        super().__init__(f"no usage hold for request {request_id!r}", status=404)


class HoldAlreadyClosed(UsageError):
    def __init__(self, request_id: str, state: str):
        super().__init__(f"request {request_id!r} is already {state}", status=409)


class UsageAccounting:
    def __init__(self, db: Database, *, pricing: PricingRegistry, ledger: CreditLedger):
        self.db = db
        self.pricing = pricing
        self.ledger = ledger

    def reserve(
        self,
        *,
        workspace_id: str,
        request_id: str,
        model: str,
        max_prompt_tokens: int = 8_000,
        max_completion_tokens: int = 2_000,
    ) -> dict:
        if not request_id:
            raise UsageError("request_id is required: it is the only guard against double charging")
        estimate = self.pricing.estimate_hold(
            model=model, max_prompt_tokens=max_prompt_tokens, max_completion_tokens=max_completion_tokens
        )
        with self.db.begin() as conn:
            existing = fetch_one(
                conn,
                "SELECT state, held_micro_usd, model FROM usage_hold WHERE request_id = :r",
                {"r": request_id},
            )
            if existing is not None:
                return {
                    "requestId": request_id,
                    "state": str(existing["state"]),
                    "heldMicroUsd": int(existing["held_micro_usd"]),
                    "duplicate": True,
                    "pricingStatus": estimate["status"],
                }
            execute(
                conn,
                "INSERT INTO usage_hold (id, workspace_id, request_id, model, held_micro_usd, state) "
                "VALUES (:i, :w, :r, :m, :h, 'held')",
                {
                    "i": new_id(),
                    "w": workspace_id,
                    "r": request_id[:200],
                    "m": model[:120],
                    "h": int(estimate["heldMicroUsd"]),
                },
            )
        return {
            "requestId": request_id,
            "state": "held",
            "heldMicroUsd": int(estimate["heldMicroUsd"]),
            "duplicate": False,
            "pricingStatus": estimate["status"],
        }

    def settle(
        self,
        *,
        request_id: str,
        prompt_tokens: int,
        completion_tokens: int,
        idempotency_key: str | None = None,
    ) -> dict:
        if prompt_tokens < 0 or completion_tokens < 0:
            raise UsageError("token counts must not be negative")
        with self.db.begin() as conn:
            row = fetch_one(
                conn,
                "SELECT id, workspace_id, model, state, held_micro_usd FROM usage_hold WHERE request_id = :r",
                {"r": request_id},
            )
            if row is None:
                raise HoldNotFound(request_id)
            state = str(row["state"])
            if state != "held":
                raise HoldAlreadyClosed(request_id, state)
            priced = self.pricing.cost_for(
                model=str(row["model"]), prompt_tokens=prompt_tokens, completion_tokens=completion_tokens
            )
            execute(
                conn,
                "UPDATE usage_hold SET state = 'settled', closed_at = now() WHERE id = :i",
                {"i": row["id"]},
            )
            identifier = idempotency_key or f"usage:{request_id}"
            execute(
                conn,
                "INSERT INTO model_usage (workspace_id, user_id, model, request_id, prompt_tokens, "
                "completion_tokens, cost_micro_usd) VALUES (:w, NULL, :m, :r, :p, :c, :cost) "
                "ON CONFLICT (request_id) DO NOTHING",
                {
                    "w": str(row["workspace_id"]),
                    "m": str(row["model"]),
                    "r": request_id[:200],
                    "p": int(prompt_tokens),
                    "c": int(completion_tokens),
                    "cost": priced["costMicroUsd"],
                },
            )
            workspace_id = str(row["workspace_id"])
        charged = None
        if priced["costMicroUsd"] is not None:
            credits = _credits_for(priced["costMicroUsd"])
            charged = self.ledger.spend(
                workspace_id=workspace_id,
                credits=credits,
                reason=f"model usage {request_id}",
                idempotency_key=f"usage-credits:{request_id}",
                request_id=request_id,
            )
        return {
            "requestId": request_id,
            "state": "settled",
            "costMicroUsd": priced["costMicroUsd"],
            "pricingStatus": priced["status"],
            "basis": priced["basis"],
            "creditsCharged": None if charged is None else charged["delta"],
            "balance": self.ledger.balance(workspace_id=workspace_id),
        }

    def release(self, *, request_id: str, reason: str = "request failed") -> dict:
        with self.db.begin() as conn:
            row = fetch_one(conn, "SELECT id, state FROM usage_hold WHERE request_id = :r", {"r": request_id})
            if row is None:
                raise HoldNotFound(request_id)
            state = str(row["state"])
            if state == "released":
                return {"requestId": request_id, "state": "released", "duplicate": True}
            if state == "settled":
                raise HoldAlreadyClosed(request_id, state)
            execute(
                conn,
                "UPDATE usage_hold SET state = 'released', reason = :why, closed_at = now() WHERE id = :i",
                {"i": row["id"], "why": reason[:200]},
            )
        return {"requestId": request_id, "state": "released", "duplicate": False, "reason": reason}

    def snapshot(self, *, workspace_id: str) -> dict:
        with self.db.read() as conn:
            rows = {}
            for state in ("held", "settled", "released"):
                row = fetch_one(
                    conn,
                    "SELECT COUNT(*) AS n, COALESCE(SUM(held_micro_usd), 0) AS held FROM usage_hold "
                    "WHERE workspace_id = :w AND state = :s",
                    {"w": workspace_id, "s": state},
                )
                rows[state] = {"count": int(row["n"]), "heldMicroUsd": int(row["held"])}
            unpriced = fetch_one(
                conn,
                "SELECT COUNT(*) AS n FROM usage_hold WHERE workspace_id = :w AND held_micro_usd = 0",
                {"w": workspace_id},
            )
        rows["unpricedOrFree"] = {"count": int(unpriced["n"])}
        rows["balance"] = self.ledger.balance(workspace_id=workspace_id)
        return rows


def _credits_for(cost_micro_usd: int) -> int:
    """1 credit = 1000 micro-USD; a partial credit rounds up so nothing is free."""

    return max(1, (int(cost_micro_usd) + 999) // 1000)
