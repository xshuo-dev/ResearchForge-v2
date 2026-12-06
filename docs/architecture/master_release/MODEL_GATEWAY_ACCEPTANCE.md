# RC21.5 — Model Gateway Acceptance

Date: 2026-12-01
Status: **PARTIAL / NOT VERIFIED** for real paid inference

## 1. What exists

| Piece | Location |
|---|---|
| Provider resolution (env → stored DPAPI config → DSH fallback) | `runtime/sidecar/server.py::_provider_factory`, `runtime/llm_provider.py` |
| Provider registry / model catalog | `runtime/research/*`, `runtime/harness/pricing.py` |
| Cost gating | `runtime/costguard/*`, `CostGuard` in the sidecar |
| Request audit + token accounting | `RequestAuditor`, `llm_call_log`, `budget_ledger` |
| Provider routes | `GET/POST /v1/provider`, `POST /v1/provider/test` |
| Settings UI | `packages/workbench-ui/src/components/pages/Models.tsx` |

## 2. Verified behaviour (offline)

```
$ .venv\Scripts\python.exe -m pytest tests/unit -q -k "provider or costguard or budget or model"
29 passed, 600 deselected in 2.67s
```

Covered: provider selection precedence, key redaction (`keyPresent`/`keyPrefix` only),
budget caps, cost ledger arithmetic, request audit records.

## 3. Credential state (values never printed)

| Variable | State |
|---|---|
| `DEEPSEEK_API_KEY` | UNSET |
| `ARK_API_KEY` | SET (46 chars) |
| `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `DASHSCOPE_API_KEY` / `ZHIPU_API_KEY` | UNSET |

`ARK_API_KEY` belongs to a paid endpoint; using it for acceptance would incur cost without
authorization, so **no model request was made** in this task. No response was fabricated.

## 4. Consequences

| Capability | Status |
|---|---|
| Provider config read/write, key storage, redaction | PASS (unit) |
| Routing / cost guard / audit | PASS (unit) |
| Real completion against a live provider | **NOT VERIFIED** |
| Real claim-verification verdict (RC6.4 model path) | **NOT VERIFIED** (unchanged from RC6.4) |
| Failover between providers | NOT VERIFIED (no live providers configured) |

## 5. What would close it

An explicit authorization to spend a bounded amount, e.g. one call to
`deepseek-chat` with a fixed prompt, then record: request id, model, tokens in/out, elapsed,
and the raw reply hash. Until then, every document must say "model inference not verified".

## 6. Verdict

**PARTIAL.** The gateway is implemented and unit-verified; live inference is blocked by
authorization, not by code. This is not a PASS.
