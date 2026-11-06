# P0D-01 — Model access diagnosis (`AccessDenied.Unpurchased`)

Date: 2026-11-06 21:00 (+08:00) · one minimal call per route, **no retries**, no account
changes, no purchases.

Evidence: `evidence/p0d_model_access.json` (sha256 `92eafabe0dc2f1e8…`),
produced by `scripts/p0d_model_access.py`.

## What was called

| route | method | purpose |
| --- | --- | --- |
| `POST {base}/chat/completions` (`deepseek-v4-flash-0731`, `max_tokens=1`) | inference | the exact call our runtime makes |
| `GET {base}/models` | authorization probe | is the key itself valid? |

Both hit `https://ws-hyq21bnl4plehena.cn-beijing.maas.aliyuncs.com/compatible-mode/v1`
(百炼 / Bailian, OpenAI-compatible mode).

## Result

`GET /models` → **HTTP 200**, 13 model entries visible
(`kimi-k3.1-pro`, `antdigital/Ling-3.1-flash`, `qwen3.8-omni-flash-realtime`, …).

`POST /chat/completions` → **HTTP 403**, 0.24 s:

```json
{"error":{"message":"Access to model denied. Please make sure you are eligible for using the model.",
"id":"e3a28d3f-5a75-99d1-bba8-7afd59cd6500","type":"AccessDenied.Unpurchased",
"code":"AccessDenied.Unpurchased"}}
```

Server `istio-envoy`, `x-request-id: e3a28d3f-5a75-99d1-bba8-7afd59cd6500`.

## Classification — **entitlement, not authentication, not quota**

| hypothesis | verdict | why |
| --- | --- | --- |
| invalid/expired API key | **ruled out** | the same key authenticates `GET /models` (200) |
| endpoint/network problem | **ruled out** | 200 on a sibling route, 403 in 0.24 s is an application answer |
| rate limit / quota exhausted | **ruled out** | the error type is `AccessDenied.Unpurchased`, not a 429 or quota code |
| **model not purchased/activated for this workspace** | **confirmed** | `AccessDenied.Unpurchased` + "make sure you are eligible" |

Cross-checks recorded earlier in this project (kept for the record, each attempted once):

- Other Bailian models (`deepseek-v4.1-flash`, `deepseek-v4-pro`, `qwen3.8-max-0902`,
  `glm-5.3`) → all 403 `AccessDenied.Unpurchased` (`evidence/p0b_model_availability.json`).
- Volcengine ARK coding-plan route → **400 `InvalidSubscription`**
  (`"Your account (2131727428) does not have a valid CodingPlan subscription"`).
- DashScope route with `QWEN_TOKEN_PLAN_API_KEY` → key authenticates (model list returns
  182 models) but inference returns **400 "Access denied, please make sure your account
  is in good standing"**.
- `OPENAI_API_KEY` → `Incorrect API key provided`; `DEEPSEEK_API_KEY` →
  `Authentication Fails … invalid`.

## Consequence for P0-D

The block is **outside the repository**: it needs a purchased/activated model on one of
the accounts. Per the operator's instruction we did **not** buy a subscription, did not
swap accounts, and did not retry in a loop. Therefore:

- **P0D-02 (agent-driven S3 cancellation) = BLOCKED** — it needs a live model.
- P0D-03 / P0D-04 were still implemented and proven without a model (see
  `docs/execution/STAGE_REPORT_P0D.md`).

## What would unblock it (operator action, one of these)

1. Activate/purchase `deepseek-v4-flash-0731` (or any served model) on the Bailian
   workspace behind `BAILIAN_API_KEY`, then re-run
   `.\.venv\Scripts\python.exe scripts\probe_llm_route.py`.
2. Point `RF_BASE_URL` / `RF_MODEL` / `RF_KEY_ENV` at any other OpenAI-compatible
   endpoint that already has entitlements (the runtime reads these env vars).
3. Subscribe to the Volcengine CodingPlan for the ARK key already on this machine.

None of these were performed here.
