"""P0 cost protection: per-model cost estimation in CNY.

A model with no verified price is reported as ``amount=None, known=False`` --
never as 0.00. Every estimate states the prices and the FX rate it used, so an
audit can tell a real cost from an unpriced one.
"""

from __future__ import annotations
import logging
import sys

from dataclasses import dataclass, field
from typing import Any

#: Default USD -> CNY rate. It is a stated assumption, not a silent one: every
#: estimate carries the rate it used, and the operator can override it with the
#: ``costguard.fx_usd_to_cny`` setting.
DEFAULT_FX_USD_CNY = 7.2

FX_SETTING_KEY = "costguard.fx_usd_to_cny"



_log = logging.getLogger(__name__)
@dataclass(frozen=True)
class CostEstimate:
    """One cost calculation, with enough context to audit it."""

    amount_cny: float | None
    known: bool
    model: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    input_price_per_1k: float | None = None
    output_price_per_1k: float | None = None
    cache_price_per_1k: float | None = None
    currency: str = ""
    fx_rate: float = 1.0
    note: str = ""
    #: ``"money"`` when the estimate carries a real amount, ``"tokens"`` when the
    #: model is unpriced and the guard gates on a token-equivalent ceiling instead.
    mode: str = "money"

    def to_dict(self) -> dict[str, Any]:
        return {
            "amountCny": self.amount_cny,
            "known": self.known,
            "model": self.model,
            "mode": self.mode,
            "inputTokens": self.input_tokens,
            "outputTokens": self.output_tokens,
            "cachedTokens": self.cached_tokens,
            "inputPricePer1k": self.input_price_per_1k,
            "outputPricePer1k": self.output_price_per_1k,
            "cachePricePer1k": self.cache_price_per_1k,
            "currency": self.currency,
            "fxRate": self.fx_rate,
            "note": self.note,
        }


def fx_rate(store: Any, default: float = DEFAULT_FX_USD_CNY) -> float:
    """The USD -> CNY rate in effect, from settings when the operator set one."""
    raw = ""
    try:
        raw = str(store.get_setting(FX_SETTING_KEY, "") or "")
    except Exception:  # noqa: BLE001 - a store without the key simply uses the default
        _log.debug("suppressed exception at %s:%d: %s", __name__, 64, sys.exc_info()[1])
        return default
    raw = raw.strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if value <= 0:
        return default
    return value


def estimate_cost_cny(
    store: Any,
    model: str,
    *,
    input_tokens: int,
    output_tokens: int,
    cached_tokens: int = 0,
) -> CostEstimate:
    """Price one call from the store's verified per-model pricing.

    Cached input is a subset of ``input_tokens``: it is priced at the cache rate
    (falling back to the input rate when no cache price is recorded) and the
    remainder is priced at the input rate, so nothing is counted twice.
    """
    in_tok = int(input_tokens or 0)
    out_tok = int(output_tokens or 0)
    cache_tok = int(cached_tokens or 0)
    if cache_tok > in_tok:
        cache_tok = in_tok

    price: dict[str, Any] | None = None
    try:
        price = store.get_model_pricing(model)
    except Exception:  # noqa: BLE001 - missing pricing must not break a run
        _log.debug("suppressed exception at %s:%d: %s", __name__, 101, sys.exc_info()[1])
        price = None

    if not price:
        return CostEstimate(
            amount_cny=None, known=False, model=model,
            input_tokens=in_tok, output_tokens=out_tok, cached_tokens=cache_tok,
            note="no price mapping for this model; the cost is unknown, not zero",
            mode="tokens",
        )

    in_price = price.get("input_price_per_1k")
    out_price = price.get("output_price_per_1k")
    cache_price = price.get("cache_price_per_1k")
    currency = str(price.get("currency") or "")

    if in_price is None and out_price is None:
        return CostEstimate(
            amount_cny=None, known=False, model=model,
            input_tokens=in_tok, output_tokens=out_tok, cached_tokens=cache_tok,
            currency=currency,
            note="price not verified; operator must record a price",
            mode="tokens",
        )

    in_price = float(in_price or 0.0)
    out_price = float(out_price or 0.0)
    cache_price = float(cache_price) if cache_price is not None else in_price

    non_cached_input = max(0, in_tok - cache_tok)
    amount_native = (
        (non_cached_input / 1000.0) * in_price
        + (cache_tok / 1000.0) * cache_price
        + (out_tok / 1000.0) * out_price
    )

    rate = fx_rate(store)
    if currency.upper() == "CNY":
        amount_cny = amount_native
        note = "priced in CNY"
    else:
        amount_cny = amount_native * rate
        note = f"priced in {currency or 'native'} at fx {rate}"

    return CostEstimate(
        amount_cny=round(amount_cny, 6),
        known=True,
        model=model,
        input_tokens=in_tok,
        output_tokens=out_tok,
        cached_tokens=cache_tok,
        input_price_per_1k=in_price,
        output_price_per_1k=out_price,
        cache_price_per_1k=cache_price,
        currency=currency,
        fx_rate=rate,
        note=note,
    )


__all__ = ["CostEstimate", "DEFAULT_FX_USD_CNY", "FX_SETTING_KEY", "estimate_cost_cny", "fx_rate"]
