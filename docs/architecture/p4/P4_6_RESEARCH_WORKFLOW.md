# P4.6 — Research Workflow

**Status:** VERIFIED (workflow engine; capability-level re-execution NOT VERIFIED)
**Date:** 2026-11-30

## Goal

A staged research workflow: 研究目标 → 文献检索 → 文献解析 → Evidence 提取 → Claim 验证 →
研究综述 → 研究计划, with task DAG, dependencies, agent assignment, execution state,
checkpoint, failure recovery, human approval and cost records — reusing the existing Durable engine
and AgentRuntime.

## Existing engine (reused, not rebuilt)

`runtime/thesis/research_workflow.py` already implements the stage DAG:

```
STAGES = [
  ("plan",         []),
  ("literature",   ["plan"]),
  ("verify",       ["literature"]),
  ("pdf",          ["verify"]),
  ("evidence",     ["pdf"]),
  ("methodology",  ["evidence"]),
  ("claim_verify", ["methodology"]),
  ("review",       ["claim_verify"]),   <-- APPROVAL_GATE
  ("quality",      ["review"]),
  ("draft",        ["quality"]),
]
```

- `STAGE_ORDER` / `APPROVAL_GATE = "review"` / `DEFAULT_MAX_ATTEMPTS = 2`.
- `_validate_dag` rejects dependencies on unknown stages.
- `start(topic, pdf_path)`, `resume(run_id, pdf_path)`, `approve(run_id, decision)` implement
  resume, retry and the human approval gate.
- State is persisted in `workflow_runs`, `workflow_steps`, `workflow_approvals` (v17) — one
  checkpoint DB per run, so concurrent runs cannot read each other's state.

Task dependency / execution is the existing **DagScheduler** (`runtime/harness/dag_scheduler.py`),
which supports `priority`, `assignee`, `requires_approval`, `pause` / `resume` /
`approve_node`, and binds the unified AgentRuntime.

Cost records come from `ResourceBudget` (`runtime/research/budget.py`) plus
`llm_call_log` / `budget_ledger` (v11).

`runtime/research/runner.py` exposes `start_workflow` / `resume_workflow` over HTTP via
`runtime/sidecar/research_routes.py`.

## P4 contribution

P4 did **not** rebuild the workflow engine. It added the capability layer that makes each stage
individually addressable and re-runnable through the registry:

| Workflow stage | Capability |
| --- | --- |
| 文献检索 | `literature_search` |
| 文献解析 | `literature_parse` |
| Evidence 提取 | `evidence_extraction` |
| Claim 验证 | `claim_verification` |
| Citation 验证 | `citation_verification` |
| 研究综述 | `literature_summarize` |
| 研究计划 / 论文生成 | `paper_generation` |
| 数据分析 | `python_analysis` |

Because each stage is a declared capability with `timeout`, `retry_policy`, `permission` and
`cost_policy`, a workflow node can be executed, checkpointed and retried without coupling to a
specific provider implementation.

## Capability-level re-execution

**NOT VERIFIED.** The registry can execute each stage independently (proven per-stage in P4.8 E2E
and the pipeline tests), but a single registry call that drives the *full* DAG end-to-end in one
shot — with per-stage checkpointing and resume driven through the registry — is not implemented as
a dedicated capability yet. The existing `ResearchWorkflow` / `ResearchRunner` already provides
that orchestration; wiring it to dispatch through the registry rather than its internal executors
is a follow-up, not a gap in capability.

## Tests

- `tests/unit/test_research_workflow.py`, `tests/integration/test_research_workflow_integration.py`
  — existing, passing.
- `tests/integration/test_p4_research_pipeline.py` — **6 passed**, covering extraction →
  claim-verification chaining with real persistence.
