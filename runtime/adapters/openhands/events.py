"""ResearchForge runtime event contract ``rf.task.event.v1`` and the OpenHands
SDK -> ResearchForge event mapping.

The contract is intentionally transport-agnostic: every runtime adapter (OpenHands
today, other agent runtimes later) must emit the same envelope so the supervisor,
the evidence recorder and the future desktop UI never depend on a vendor event
schema.

Envelope
--------
{
  "schema": "rf.task.event.v1",
  "task_id": "task_...",           # supervisor-issued, stable across the task
  "seq": 1,                        # strictly increasing per task, gapless
  "ts": "2026-11-06T18:00:00.000000+08:00",
  "type": "tool.started",          # see EVENT_TYPES
  "source": {
      "runtime": "openhands",
      "raw_event_type": "ActionEvent",   # verbatim SDK class name
      "raw_event_id": "..."             # SDK event id when available
  },
  "payload": { ... }               # type-specific, see below
}

Event types and payload keys
----------------------------
task.created       goal, workspace
task.started       -
task.input         text (user turn that starts the task)
agent.message      text
tool.started       tool_name, action (JSON-safe), tool_call_id
tool.finished      tool_name, tool_call_id, ok, exit_code, observation (truncated),
                   metadata (working_dir/pid/...)
tool.error         tool_name, tool_call_id, error
artifact.created   path (workspace-relative), bytes, sha256, mime
approval.requested tool_name, action, risk
approval.granted   tool_name
approval.denied    tool_name, reason
task.paused        -
task.interrupted   reason
task.completed     status, iterations, tokens, artifacts
task.failed        error, classification
task.cancelled     reason, terminated_pids
task.cancellation_failed  reason, survivors, terminated_pids, message
runtime.log        message, level      (adapter-level diagnostics)
token.usage        prompt_tokens, completion_tokens, total_tokens, cost_usd

Raw SDK events are never dropped silently: every event the SDK emits is either
mapped to one of the above or recorded in ``DROPPED_EVENT_TYPES`` with a reason,
so an audit can prove nothing was hidden.
"""

from __future__ import annotations
import logging
import sys

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Iterable

SCHEMA = "rf.task.event.v1"

EVENT_TYPES = (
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
    # ---- DAG / Research Director orchestration --------------------------------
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
    # ---- output integrity / isolation -----------------------------------------
    "artifact.missing",
    "artifact.rejected",
    "artifact.registered",
    "workspace.violation",
    "deliverable.registered",
)

#: SDK events that are intentionally not mapped to an rf event, with the reason.
#: Streaming/token-delta and state-snapshot events are high-frequency bookkeeping
#: with no product meaning; the final state is always represented by a mapped
#: event (agent.message / task.completed).
DROPPED_EVENT_TYPES = {
    "StreamingDeltaEvent": "token-level streaming frame, no product meaning",
    "TokenEvent": "incremental token id stream",
    "ConversationStateUpdateEvent": "internal state snapshot, duplicated by mapped events",
    "CondensationRequestEvent": "memory compaction bookkeeping",
    "CondensationEvent": "memory compaction bookkeeping",
    "CondensationSummaryEvent": "memory compaction bookkeeping",
}

CST = timezone(timedelta(hours=8))
_OBSERVATION_LIMIT = 4000



_log = logging.getLogger(__name__)
def now_iso() -> str:
    return datetime.now(CST).isoformat(timespec="microseconds")


def _json_safe(value: Any, _depth: int = 0) -> Any:
    """Best-effort conversion of SDK pydantic models into stable JSON values."""
    if _depth > 6:
        return "<max-depth>"
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v, _depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        items = [_json_safe(v, _depth + 1) for v in value]
        if isinstance(value, set):
            items = sorted(items, key=repr)
        return items
    for attr in ("model_dump", "dict"):
        dump = getattr(value, attr, None)
        if callable(dump):
            try:
                return _json_safe(dump(mode="json"), _depth + 1)
            except TypeError:
                try:
                    return _json_safe(dump(), _depth + 1)
                except Exception:  # noqa: BLE001 - never let telemetry break a run
                    _log.debug("suppressed exception at %s:%d: %s", __name__, 151, sys.exc_info()[1])
                    break
            except Exception:  # noqa: BLE001  # noqa: BLE001 - external process/format: a failure is reported, not fatal
                _log.debug("suppressed exception at %s:%d: %s", __name__, 153, sys.exc_info()[1])
                break
    return repr(value)


def truncate(text: str, limit: int = _OBSERVATION_LIMIT) -> dict[str, Any]:
    """Truncate long tool output but keep a verifiable record of the original."""
    if len(text) <= limit:
        return {"text": text, "truncated": False, "original_length": len(text)}
    return {
        "text": text[:limit],
        "truncated": True,
        "original_length": len(text),
        "sha256_full": hashlib.sha256(text.encode("utf-8", "replace")).hexdigest(),
    }


@dataclass(frozen=True)
class RuntimeEvent:
    """One record of the ``rf.task.event.v1`` contract."""

    type: str
    task_id: str
    seq: int
    payload: dict[str, Any] = field(default_factory=dict)
    raw_event_type: str | None = None
    raw_event_id: str | None = None
    runtime: str = "openhands"
    ts: str = field(default_factory=now_iso)

    def __post_init__(self) -> None:
        if self.type not in EVENT_TYPES:
            raise ValueError(f"unknown rf.task.event.v1 type: {self.type!r}")

    def to_json(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "task_id": self.task_id,
            "seq": self.seq,
            "ts": self.ts,
            "type": self.type,
            "source": {
                "runtime": self.runtime,
                "raw_event_type": self.raw_event_type,
                "raw_event_id": self.raw_event_id,
            },
            "payload": self.payload,
        }


def _text_of(content: Any) -> str:
    """Flatten an SDK message ``content`` (str or list of TextContent) to text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, (list, tuple)):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            else:
                text = getattr(item, "text", None)
                parts.append(text if isinstance(text, str) else repr(item))
        return "\n".join(parts)
    text = getattr(content, "text", None)
    return text if isinstance(text, str) else repr(content)


def _exit_code(observation: Any) -> int | None:
    """Pull the process exit code out of an ObservationEvent payload."""
    for holder_name in ("metadata", "observation"):
        holder = getattr(observation, holder_name, None)
        if holder is None:
            continue
        for attr in ("exit_code", "return_code"):
            value = getattr(holder, attr, None)
            if isinstance(value, int):
                return value
        inner = getattr(holder, "metadata", None)
        code = getattr(inner, "exit_code", None)
        if isinstance(code, int):
            return code
    return None


def _first_line(text: str, limit: int = 400) -> str:
    """The first non-empty line of tool output, for a compact error field."""
    for line in str(text or "").splitlines():
        if line.strip():
            return line.strip()[:limit]
    return ""


def map_event(
    task_id: str,
    seq: int,
    event: Any,
    *,
    emitted_at: str | None = None,
) -> list[RuntimeEvent]:
    """Map one raw OpenHands SDK event to zero or more ``rf.task.event.v1`` events.

    Duck-typed on purpose: the mapping is unit-testable with lightweight fakes and
    keeps working if the SDK adds fields.
    """
    raw_type = type(event).__name__
    raw_id = getattr(event, "id", None)
    common = {
        "raw_event_type": raw_type,
        "raw_event_id": raw_id if isinstance(raw_id, str) else None,
    }
    if emitted_at:
        common["ts"] = emitted_at

    def make(ev_type: str, payload: dict[str, Any]) -> RuntimeEvent:
        return RuntimeEvent(type=ev_type, task_id=task_id, seq=seq, payload=payload, **common)

    if raw_type == "SystemPromptEvent":
        return [
            make(
                "runtime.log",
                {
                    "level": "info",
                    "message": "system prompt mounted",
                    "tools": sorted(
                        getattr(t, "name", repr(t))
                        for t in (getattr(event, "tools", None) or [])
                    ),
                },
            )
        ]

    if raw_type == "MessageEvent":
        sender = str(getattr(event, "sender", "") or getattr(event, "source", "") or "")
        llm_message = getattr(event, "llm_message", None)
        text = _text_of(getattr(llm_message, "content", None))
        if sender.lower().endswith("user") or sender.lower() == "user":
            return [make("task.input", {**truncate(text), "sender": sender})]
        return [
            make(
                "agent.message",
                {
                    **truncate(text),
                    "sender": sender,
                    "reasoning": bool(getattr(event, "reasoning_content", None)),
                    "tool_calls": len(getattr(llm_message, "tool_calls", None) or []),
                },
            )
        ]

    if raw_type == "ActionEvent":
        return [
            make(
                "tool.started",
                {
                    "tool_name": getattr(event, "tool_name", None),
                    "tool_call_id": getattr(event, "tool_call_id", None),
                    "action": _json_safe(getattr(event, "action", None)),
                    "security_risk": _json_safe(getattr(event, "security_risk", None)),
                    "summary": getattr(event, "summary", None),
                },
            )
        ]

    if raw_type == "ObservationEvent":
        observation = getattr(event, "observation", None)
        text = _text_of(getattr(observation, "content", None)) or _text_of(observation)
        exit_code = _exit_code(observation)
        ok = exit_code is None or exit_code == 0
        payload: dict[str, Any] = {
            "tool_name": getattr(event, "tool_name", None),
            "tool_call_id": getattr(event, "tool_call_id", None),
            "ok": ok,
            "exit_code": exit_code,
            "observation": truncate(text),
            "summary": getattr(event, "summary", None),
            "observation_type": type(observation).__name__,
        }
        if not ok:
            payload["error"] = _first_line(text) or f"tool exited with code {exit_code}"
        return [
            make(
                "tool.finished",
                payload,
            )
        ]

    if raw_type == "UserRejectObservation":
        return [
            make(
                "approval.denied",
                {
                    "tool_name": getattr(event, "tool_name", None),
                    "tool_call_id": getattr(event, "tool_call_id", None),
                    "reason": getattr(event, "rejection_reason", None),
                },
            )
        ]

    if raw_type == "AgentErrorEvent":
        return [
            make(
                "tool.error",
                {
                    "tool_name": getattr(event, "tool_name", None),
                    "tool_call_id": getattr(event, "tool_call_id", None),
                    "error": getattr(event, "error", None),
                    "classification": _json_safe(getattr(event, "classification", None)),
                },
            )
        ]

    if raw_type == "PauseEvent":
        return [make("task.paused", {})]

    if raw_type == "InterruptEvent":
        return [make("task.interrupted", {"reason": "interrupt requested"})]

    if raw_type == "ConversationErrorEvent":
        return [
            make(
                "task.failed",
                {
                    "error": getattr(event, "detail", None) or getattr(event, "code", None),
                    "classification": getattr(event, "code", None),
                },
            )
        ]

    if raw_type == "ActionConfirmationRequestEvent":
        return [
            make(
                "approval.requested",
                {
                    "tool_name": getattr(event, "tool_name", None),
                    "risk": _json_safe(getattr(event, "risk", None)),
                },
            )
        ]

    if raw_type in DROPPED_EVENT_TYPES:
        return []

    return [
        make(
            "runtime.log",
            {
                "level": "debug",
                "message": f"unmapped SDK event {raw_type}",
                "unmapped": True,
            },
        )
    ]


def artifact_event(
    task_id: str,
    seq: int,
    path: str,
    data: bytes,
    *,
    mime: str | None = None,
) -> RuntimeEvent:
    """Build an ``artifact.created`` event for a file the run produced."""
    return RuntimeEvent(
        type="artifact.created",
        task_id=task_id,
        seq=seq,
        payload={
            "path": path,
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "mime": mime,
        },
        raw_event_type="filesystem.watch",
    )


def sniff_mime(path: str) -> str:
    suffix = Path(path).suffix.lower()
    return {
        ".csv": "text/csv",
        ".png": "image/png",
        ".md": "text/markdown",
        ".py": "text/x-python",
        ".log": "text/plain",
        ".json": "application/json",
        ".txt": "text/plain",
    }.get(suffix, "application/octet-stream")


def known_files(
    root: Path,
    patterns: Iterable[str] = ("*",),
    excludes: Iterable[str] = (".runtime", ".git", ".venv", "__pycache__", "execution.log"),
) -> dict[str, tuple[int, int]]:
    """Snapshot of ``relpath -> (size, mtime_ns)`` used to detect new artifacts.

    ``excludes`` drops runtime bookkeeping (the SDK's own persistence tree, the
    venv, bytecode caches) and the event log itself, so ``artifact.created`` only
    reports files the *agent* produced. Without this the artifact stream is
    dominated by internal state files and the real deliverables are buried.
    """
    excluded = tuple(excludes)
    snapshot: dict[str, tuple[int, int]] = {}
    for pattern in patterns:
        for path in root.rglob(pattern):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            if any(part in excluded for part in Path(rel).parts):
                continue
            if rel in excluded:
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            snapshot[rel] = (stat.st_size, stat.st_mtime_ns)
    return snapshot
