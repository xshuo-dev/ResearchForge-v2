"""Model pricing registry (P6-04).

Two rules, both learned from the P0 finding that litellm had no mapping for the
model we actually used:

1. A price is a row with a source and an effective date, not a constant in code.
2. When no row exists the answer is `known: false` and the cost is `None`. A zero
   would be a lie that survives into invoices.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..cloud.store import Database, execute, fetch_one


class PricingError(RuntimeError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Price:
    id: str
    model: str
    currency: str
    prompt_micro_usd_per_mtok: int | None
    completion_micro_usd_per_mtok: int | None
    known: bool
    source: str

    def describe(self) -> dict:
        return {
            "priceId": self.id,
            "model": self.model,
            "currency": self.currency,
            "promptMicroUsdPerMtok": self.prompt_micro_usd_per_mtok,
            "completionMicroUsdPerMtok": self.completion_micro_usd_per_mtok,
            "known": self.known,
            "source": self.source,
        }


class PricingRegistry:
    def __init__(self, db: Database):
        self.db = db

    def register(
        self,
        *,
        price_id: str,
        model: str,
        prompt_micro_usd_per_mtok: int | None,
        completion_micro_usd_per_mtok: int | None,
        source: str,
        currency: str = "USD",
    ) -> dict:
        if not price_id or not model:
            raise PricingError("price id and model are required")
        known = prompt_micro_usd_per_mtok is not None and completion_micro_usd_per_mtok is not None
        for value in (prompt_micro_usd_per_mtok, completion_micro_usd_per_mtok):
            if value is not None and value < 0:
                raise PricingError("a negative price is not a discount")
        with self.db.begin() as conn:
            execute(
                conn,
                "INSERT INTO price (id, model, currency, prompt_micro_usd_per_mtok, "
                "completion_micro_usd_per_mtok, known, source) "
                "VALUES (:id, :m, :c, :p, :q, :k, :s) ON CONFLICT (id) DO NOTHING",
                {
                    "id": price_id[:80],
                    "m": model[:120],
                    "c": currency[:8],
                    "p": prompt_micro_usd_per_mtok,
                    "q": completion_micro_usd_per_mtok,
                    "k": known,
                    "s": source[:200],
                },
            )
        return self.lookup(model)

    def lookup(self, model: str) -> dict:
        with self.db.read() as conn:
            row = fetch_one(
                conn,
                "SELECT * FROM price WHERE model = :m ORDER BY effective_from DESC, id DESC LIMIT 1",
                {"m": model},
            )
        if row is None:
            return {
                "status": "unknown",
                "known": False,
                "model": model,
                "reason": "no price row for this model; cost is reported as unknown, never zero",
            }
        price = Price(
            id=str(row["id"]),
            model=str(row["model"]),
            currency=str(row["currency"]),
            prompt_micro_usd_per_mtok=None if row["prompt_micro_usd_per_mtok"] is None else int(row["prompt_micro_usd_per_mtok"]),
            completion_micro_usd_per_mtok=(
                None if row["completion_micro_usd_per_mtok"] is None else int(row["completion_micro_usd_per_mtok"])
            ),
            known=bool(row["known"]),
            source=str(row["source"]),
        )
        payload = price.describe()
        payload["status"] = "known" if price.known else "unknown"
        return payload

    def cost_for(self, *, model: str, prompt_tokens: int, completion_tokens: int) -> dict:
        price = self.lookup(model)
        if not price.get("known"):
            return {
                "costMicroUsd": None,
                "status": "unknown",
                "price": price,
                "basis": {"promptTokens": int(prompt_tokens), "completionTokens": int(completion_tokens)},
            }
        prompt_rate = int(price["promptMicroUsdPerMtok"])
        completion_rate = int(price["completionMicroUsdPerMtok"])
        # Integer arithmetic only: rounding at the end keeps replays identical.
        prompt_cost = (int(prompt_tokens) * prompt_rate + 999_999) // 1_000_000
        completion_cost = (int(completion_tokens) * completion_rate + 999_999) // 1_000_000
        return {
            "costMicroUsd": prompt_cost + completion_cost,
            "status": "known",
            "price": price,
            "basis": {
                "promptTokens": int(prompt_tokens),
                "completionTokens": int(completion_tokens),
                "promptMicroUsd": prompt_cost,
                "completionMicroUsd": completion_cost,
            },
        }

    def estimate_hold(self, *, model: str, max_prompt_tokens: int, max_completion_tokens: int) -> dict:
        """Reserve against the ceiling a request could reach, not its expected size."""

        priced = self.cost_for(
            model=model, prompt_tokens=max_prompt_tokens, completion_tokens=max_completion_tokens
        )
        if priced["costMicroUsd"] is None:
            return {"heldMicroUsd": 0, "status": "unknown", "reason": "unpriced model: nothing to reserve"}
        return {"heldMicroUsd": priced["costMicroUsd"], "status": "known", "price": priced["price"]}
