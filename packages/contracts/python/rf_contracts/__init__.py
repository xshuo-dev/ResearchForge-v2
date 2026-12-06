"""Python side of the `rf.task.event.v1` contract (P0C-06).

The canonical implementation lives in `runtime/adapters/openhands/events.py`; this
module is the *published* face of the contract, so the desktop shell, the web build
and the supervisor can all validate the same rules:

* `packages/contracts/ts/index.ts` carries the TypeScript twin of these constants;
* `tests/contracts` asserts the two copies and the adapter agree, so a drift here
  breaks the build instead of producing unreadable logs at runtime.

Nothing here mutates an event: validation returns problems, the caller decides.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

SCHEMA = "rf.task.event.v1"

EVENT_TYPES: tuple[str, ...] = (
    "task.created",
    "task.started",
    "task.input",
    "agent.message",
    "tool.started",
    "tool.finished",
    "tool.error",
    "artifact.created",
    "approval.requested",
    "approval.granted",
    "approval.denied",
    "task.paused",
    "task.interrupted",
    "task.completed",
    "task.failed",
    "task.cancelled",
    "task.cancellation_failed",
    "runtime.log",
    "token.usage",
    "task.ready",
    "task.waiting_dependency",
    "task.retrying",
    "agent.dispatched",
    "agent.started",
    "agent.completed",
    "agent.failed",
    "agent.retrying",
    "dag.started",
    "dag.node.completed",
    "dag.node.failed",
    "dag.completed",
    "dag.failed",
    "dag.cancelled",
    "dag.interrupted",
    "artifact.missing",
    "artifact.rejected",
    "artifact.registered",
    "workspace.violation",
    "deliverable.registered",
)

TERMINAL_EVENT_TYPES: tuple[str, ...] = ("task.completed", "task.failed", "task.cancelled")

RECORD_KEYS: tuple[str, ...] = ("schema", "task_id", "seq", "ts", "type", "source", "payload")
SOURCE_KEYS: tuple[str, ...] = ("runtime", "raw_event_type", "raw_event_id")

_STATE_BY_EVENT = {
    "task.completed": "completed",
    "task.failed": "failed",
    "task.cancelled": "cancelled",
    "task.cancellation_failed": "failed_cancellation",
    "task.paused": "paused",
}


def validate_record(record: Any) -> list[str]:
    """Return a list of problems; an empty list means the record is renderable."""
    problems: list[str] = []
    if not isinstance(record, Mapping):
        return ["record is not an object"]
    for key in RECORD_KEYS:
        if key not in record:
            problems.append(f"missing key: {key}")
    schema = record.get("schema")
    if isinstance(schema, str) and schema != SCHEMA:
        problems.append(f"unexpected schema: {schema}")
    seq = record.get("seq")
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
        problems.append("seq must be a positive integer")
    kind = record.get("type")
    if isinstance(kind, str) and kind not in EVENT_TYPES:
        problems.append(f"unknown event type: {kind}")
    source = record.get("source")
    if not isinstance(source, Mapping):
        problems.append("source must be an object")
    else:
        for key in SOURCE_KEYS:
            if key not in source:
                problems.append(f"missing source key: {key}")
    payload = record.get("payload")
    if not isinstance(payload, Mapping):
        problems.append("payload must be an object")
    return problems


def derive_run_state(events: Iterable[Mapping[str, Any]]) -> str:
    """Last terminal event wins; an untouched log is `unknown`."""
    state = "unknown"
    for event in events:
        kind = str(event.get("type", ""))
        if kind in _STATE_BY_EVENT:
            state = _STATE_BY_EVENT[kind]
        elif kind == "task.started" and state == "unknown":
            state = "running"
    return state
