"""ResearchForge Model Pricing Registry.

Records per-model token pricing so the Harness can report real cost estimates
for model calls. Prices live in the store's model_pricing table. A model with no
recorded price reports status "unknown" and a null cost -- never a fabricated
number.

Token counts themselves come from the real token.usage events emitted by the
OpenHands adapter, so the inputs to a cost estimate are always real.
"""

from __future__ import annotations

from typing import Any

# Seed entries for the models the Harness routes to. Prices are left unset
# (None) until the operator records a verified price from the official pricing
# page. We deliberately do NOT invent numbers.
_SEED_MODELS = [
    "deepseek-flash",
    "deepseek-v4-pro",
    "deepseek-chat",
    "deepseek-reasoner",
]


class PricingRegistry:
    """Per-model pricing lookup and cost estimation."""

    def __init__(self, store: Any) -> None:
        self.store = store
        self._seed()

    def _seed(self) -> None:
        for model in _SEED_MODELS:
            if self.store.get_model_pricing(model) is None:
                self.store.save_model_pricing(
                    model,
                    input_price_per_1k=None,
                    output_price_per_1k=None,
                    cache_price_per_1k=None,
                    currency="USD",
                    source="unverified",
                )

    def get_price(self, model: str) -> dict[str, Any] | None:
        return self.store.get_model_pricing(model)

    def set_price(
        self,
        model: str,
        *,
        input_price_per_1k: float | None,
        output_price_per_1k: float | None,
        cache_price_per_1k: float | None,
        currency: str = "USD",
        source: str = "manual",
    ) -> dict[str, Any]:
        return self.store.save_model_pricing(
            model,
            input_price_per_1k=input_price_per_1k,
            output_price_per_1k=output_price_per_1k,
            cache_price_per_1k=cache_price_per_1k,
            currency=currency,
            source=source,
        )

    def list(self) -> list[dict[str, Any]]:
        return self.store.list_model_pricing()

    def compute_cost(self, model: str, usage: dict[str, Any]) -> dict[str, Any]:
        """Estimate cost for one model call from real token counts."""
        price = self.get_price(model)
        if not price:
            return {
                "model": model,
                "cost": None,
                "status": "unknown",
                "reason": "no price recorded for this model",
            }
        inp = price.get("input_price_per_1k")
        out = price.get("output_price_per_1k")
        if inp is None and out is None:
            return {
                "model": model,
                "cost": None,
                "status": "unknown",
                "reason": "price not verified; operator must record a price",
            }
        prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
        completion_tokens = int(usage.get("completion_tokens", 0) or 0)
        cache_tokens = int(usage.get("cache_read_tokens", 0) or 0)
        cost = 0.0
        if inp is not None:
            cost += (prompt_tokens / 1000.0) * float(inp)
        if out is not None:
            cost += (completion_tokens / 1000.0) * float(out)
        cache_price = price.get("cache_price_per_1k")
        if cache_price is not None and cache_tokens:
            cost += (cache_tokens / 1000.0) * float(cache_price)
        return {
            "model": model,
            "cost": round(cost, 6),
            "currency": price.get("currency", "USD"),
            "status": "known",
            "input_tokens": prompt_tokens,
            "output_tokens": completion_tokens,
            "cache_tokens": cache_tokens,
        }

    def aggregate_usage(self, task_id: str) -> dict[str, Any]:
        """Sum every token.usage event for one task into real totals."""
        totals = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cache_read_tokens": 0,
            "total_tokens": 0,
            "llm_calls": 0,
        }
        since = 0
        while True:
            events = self.store.events_page(task_id, since_seq=since, limit=500)
            if not events:
                break
            for ev in events:
                since = max(since, int(ev["seq"]))
                if ev.get("type") == "token.usage":
                    payload = ev.get("payload", {})
                    totals["prompt_tokens"] += int(payload.get("prompt_tokens", 0) or 0)
                    totals["completion_tokens"] += int(payload.get("completion_tokens", 0) or 0)
                    totals["cache_read_tokens"] += int(payload.get("cache_read_tokens", 0) or 0)
                    totals["total_tokens"] += int(payload.get("total_tokens", 0) or 0)
                    totals["llm_calls"] += 1
            if len(events) < 500:
                break
        return totals
