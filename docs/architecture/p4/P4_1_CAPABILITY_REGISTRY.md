# P4.1 — Research Capability Registry

**Status:** VERIFIED
**Date:** 2026-11-30

## Goal

Give ResearchForge a single, auditable entry point for every research capability. Business code
and the UI reach capabilities through the registry instead of importing each provider or service
directly, so the research domain stays owned by ResearchForge and is never scattered into an
external harness.

## Deliverables

| File | Role |
| --- | --- |
| `runtime/research/registry.py` | `Capability` dataclass, `CapabilityRegistry` (register / get / list / describe / execute), `CapabilityError`, `ExecutionError` |
| `runtime/research/capabilities.py` | The 8 capability declarations bound to real executors |
| `runtime/sidecar/server.py` | Sidecar builds `self.capabilities` at startup |
| `runtime/sidecar/research_routes.py` | HTTP routes for list / get / execute |

## The `Capability` declaration

Every capability carries all 11 required fields:

`capability_id`, `capability_name`, `description`, `input_schema`, `output_schema`, `provider`,
`execution_mode`, `timeout`, `retry_policy`, `permission`, `cost_policy`, plus `validation_rules`.

`execution_mode` is one of `deterministic` | `network` | `model` | `sandboxed`.

## The eight registered capabilities

| capability_id | Name | Provider | Mode | Permission |
| --- | --- | --- | --- | --- |
| `literature_search` | 文献检索 | crossref+openalex+semantic_scholar+arxiv | network | `research.literature.search` |
| `literature_parse` | 文献解析 | pypdf | deterministic | `research.literature.parse` |
| `literature_summarize` | 文献摘要 | pypdf | deterministic | `research.literature.read` |
| `evidence_extraction` | Evidence Extraction | pypdf+evidence_graph | deterministic | `research.evidence.write` |
| `claim_verification` | Claim Verification | claim_verifier | deterministic | `research.claim.verify` |
| `citation_verification` | Citation Verification | crossref+openalex+semantic_scholar | network | `research.citation.verify` |
| `python_analysis` | Python 数据分析 | cpython | sandboxed | `research.python.execute` |
| `paper_generation` | 论文生成 | thesis_writer | model | `research.paper.write` |

All eight are registered against **real executors**, not stubs. `paper_generation` wraps the
existing `ThesisWriter`; the others wrap the existing literature, evidence and verification
services. The registry never re-implements a stage of the pipeline.

## Execution contract

`registry.execute(capability_id, **kwargs)`:

1. rejects unknown ids (`CapabilityError`);
2. rejects a declared capability with no executor;
3. validates required input-schema fields and each validation rule **before** calling out;
4. converts camelCase call keys to snake_case once, at the dispatch boundary;
5. runs the executor on a daemon thread named `capability-<id>` under the declared `timeout`;
6. raises `ExecutionError` on timeout; re-raises `CapabilityError` from an executor unchanged so
   the real reason is not hidden.

## Real evidence

- Registry probe: 8 capabilities listed, all 11 fields populated, validation and unknown-id
  refusals confirmed, and `python_analysis` ran a real script returning `1024`.
- Sidecar probe: `Sidecar(...).capabilities` is a real `CapabilityRegistry` with 8 entries.
- Route probe: `GET /v1/research/capabilities` → 200 count 8; `GET .../literature_search` →
  200 with `inputSchema.required = [projectId, query]`; `POST .../execute` for
  `python_analysis` → 200 `status: ok`, `stdoutTail: "1024"`; missing kwarg → 400;
  unknown project → 400 with the real reason.

## Tests

- `tests/unit/test_p4_capability_registry.py` — **24 passed** (declaration surface, validation,
  timeout, error propagation, thread naming, camelCase dispatch, project gate, document parsing).
- `tests/integration/test_p4_capability_routes.py` — **9 passed**.

## Not done (honest limits)

- `cost_policy` declares `billable: true` for `paper_generation` but token prices are not yet wired
  into per-capability billing (the existing `llm_call_log` / `budget_ledger` still account model
  calls). Per-capability cost accounting is **NOT VERIFIED**.
- `retry_policy` is declared and documented; automatic retry is **NOT VERIFIED** (no retry loop is
  implemented in the registry yet — it records the policy).
