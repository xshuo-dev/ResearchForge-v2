# P0D-07 — Pricing version and real token facts

Date: 2026-11-06 · scope: make sure the product never presents an unknown price as `0.00`.

## 1. Why cost is unknown for our model

Real measurement (`.venv`, `litellm` **1.105.7**, `litellm.model_cost` has **4758** entries):

```
model_in_cost_map('deepseek-v4-flash-0731')            -> False
model_in_cost_map('openai/deepseek-v4-flash-0731')     -> False
nearest entries: aiand/deepseek-ai/deepseek-v4-flash, aihubmix/deepseek-v4-flash, …
```

The provider route we use is Bailian's OpenAI-compatible endpoint, and litellm has no
price entry for that model id under that provider, so it emits
`Cost calculation failed: This model isn't mapped yet` and reports `accumulated_cost = 0.0`.
**A 0.0 that comes from a missing price table is not a price.**

## 2. What the runtime now reports instead

`OpenHandsRuntimeAdapter.usage()` (`runtime/adapters/openhands/adapter.py`):

| field | meaning |
| --- | --- |
| `accumulated_cost_usd` | `float` when priced, **`null` when not priced** (never a fake `0.0`) |
| `cost_is_known` | `false` when litellm could not price the call |
| `pricing_status` | `"known"` / `"unknown"` |
| `pricing_note` | human-readable reason when unknown |

These fields ride on every `token.usage` event, so the UI and any downstream ledger can
distinguish "free" from "unpriced".

Regression tests (`tests/runtime-integration/test_usage_accounting.py`):

- `test_unknown_price_is_never_reported_as_zero` — asserts `accumulated_cost_usd is None`,
  `cost_is_known is False`, `pricing_status == "unknown"`.
- `test_known_price_is_reported_as_a_number` — a priced call still reports `0.0012`.

## 3. Real token facts (measured, not estimated)

All numbers come from the SDK's own `metrics` captured during real runs
(`evidence/p0b_run.json`, sha256 `22bec4bc9e3cba2f…`):

| run | prompt | completion | reasoning | cache read | total | llm calls | cost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| SDK LLM probe | 96 | 33 | 22 | — | 129 | 1 | unknown |
| adapter smoke | 6 626 | 129 | 32 | 3 072 | 6 755 | 2 | unknown |
| S1 research task | 32 813 | 2 557 | 1 245 | 27 392 | 35 370 | 6 | unknown |
| S2 approval (approve) | 6 745 | 404 | 68 | 4 864 | 7 149 | 2 | unknown |
| S2 approval (reject) | 3 243 | 222 | 75 | 1 792 | 3 465 | 1 | unknown |
| aggregated (S1+S2) | 42 801 | 3 183 | 1 388 | — | 45 984 | 9 | unknown |

Cache hits are **not** free: `cache_read` tokens are reported separately precisely so a
billing report can price them at the provider's cache-read rate instead of pretending
they cost nothing.

## 4. Usage schema (stable contract for later billing work)

```json
{
  "type": "token.usage",
  "payload": {
    "model": "openai/deepseek-v4-flash-0731",
    "prompt_tokens": 32813, "completion_tokens": 2557, "reasoning_tokens": 1245,
    "cache_read_tokens": 27392, "total_tokens": 35370, "llm_calls": 6,
    "accumulated_cost_usd": null, "cost_is_known": false,
    "pricing_status": "unknown",
    "pricing_note": "no price mapping for this model; the cost is unknown, not zero",
    "phase": "run_prompt",
    "delta": {"prompt_tokens": 32813, "completion_tokens": 2557, "llm_calls": 6}
  }
}
```

`phase` ∈ {`run_prompt`, `approve_and_continue`, `close`}, and `delta` is this phase's
increment — the pair makes one expensive turn visible without re-summing history.

## 5. What is still missing (explicitly not done)

- No provider invoice was read, so **no monetary total is claimed anywhere** in this
  repo. Where a price is required, the documents say "费用未知" instead of a number.
- No price table for the Bailian model id was added; that belongs to the billing phase
  (P6/P7) where a real provider contract exists.
