# ADR 0007 — which layer owns the loop: LangGraph or OpenHands

Status: accepted · Date: 2026-11-07 · Stage: P4-01 · Supersedes nothing

## Context

P4 introduces a staged research workflow (plan → retrieve → draft → check → revise)
on top of the agent runtime that already exists. Two systems can loop:

- **OpenHands SDK (the `AgentRunner`)** — one conversation, one agent, its own tool
  loop: the model picks tools until it stops. It owns *how a single turn is carried
  out*.
- **LangGraph** — a graph of steps with a checkpointer; it owns *which step runs
  next and what is persisted between steps*.

Having both drive the same conversation would give the product two top-level
executors: the workflow would ask the agent for a step, and the agent would keep
running turns of its own, so a "pause for human review" would not actually pause
anything. That is the failure the acceptance criterion calls "无双重顶层执行器".

## Decision

**LangGraph owns the stage graph. OpenHands owns the tool loop inside one stage.**

Concretely:

1. The workflow graph is the only thing that advances stages, and it is driven by
   `ResearchWorkflow` (`runtime/research/workflow.py`). It persists a checkpoint per
   node through `langgraph.checkpoint.sqlite.SqliteSaver`.
2. A stage node either runs local code (experiment templates, verification) or asks
   the `AgentRunner` for **exactly one bounded turn** with an explicit
   `max_iterations` and an explicit prompt. The node waits for that turn to become
   terminal; it never lets an agent run unattended across stages.
3. Human review is a LangGraph `interrupt()`. When the graph stops, the sidecar
   records `approval.requested`, and only `approve`/`deny` resumes the graph. No
   stage can bypass this because the node cannot run again until the graph resumes.
4. The agent's own tool loop stays enabled inside a turn (that is what makes the
   agent useful) but its bounds are the stage's budget: iterations, wall clock and
   token ceiling are checked by the supervisor that already exists.

## Rejected options

- **OpenHands as the only driver** (a "research" system prompt on one long
  conversation): no durable checkpoint, no deterministic stage ordering, and a
  crashed app cannot resume mid-pipeline. Rejected.
- **LangGraph nodes calling OpenHands tools directly** (bypassing the agent): the
  workflow would need to re-implement tool selection and could not use the model to
  recover from a failed tool call. Rejected as a regression against P1.
- **A queue of agent turns with the graph only as a label**: this is exactly the
  dual-executor failure mode — the graph believes it controls a step that the agent
  is still running. Rejected.
- **Two separate databases (graph checkpoints + sidecar SQLite) with no link**:
  recovery would not know which task a checkpoint belongs to. Rejected; the
  checkpoint table shares the project's SQLite file and every checkpoint row is
  keyed by the run's `task_id`.

## Consequences

- A stage transition can only happen at a checkpoint boundary, so "pause" is real
  and resumable, and a crash loses at most one stage's work.
- The workflow cannot outsource planning to the model implicitly: each stage prompt
  and its budget are explicit code, which is worse for open-ended exploration and
  better for auditability.
- Every stage costs at least one agent turn or one local run; a 6-stage thesis
  outline therefore costs at least 6 turns, which is priced into the P4 budget.
- The LangGraph dependency (`langgraph 1.2.20`, `langgraph-checkpoint-sqlite 3.1.3`,
  MIT) is now part of the runtime; it is recorded in the licence audit with the rest.
