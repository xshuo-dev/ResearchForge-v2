"""The rf.task.event.v1 contract: mapping, schema and log integrity.

These are offline tests of the mapping code and of the *real* execution logs the
P0-B live runs produced. They do not replace the live evidence (see
``evidence/p0b_run.json``); they pin the contract so a regression is caught
without spending model tokens.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime.adapters.openhands.events import (
    DROPPED_EVENT_TYPES,
    EVENT_TYPES,
    SCHEMA,
    map_event,
)

ROOT = Path(__file__).resolve().parents[2]


def _message_event(text: str, sender: str = "agent", **extra):
    """A stand-in with the same *class name* and shape the SDK's MessageEvent has.

    The mapper dispatches on ``type(event).__name__``, so the class name matters.
    """
    cls = type("MessageEvent", (), {})
    event = cls()
    event.llm_message = SimpleNamespace(content=[SimpleNamespace(text=text)])
    event.sender = sender
    event.source = sender
    event.reasoning_content = extra.get("reasoning_content")
    return event


def test_schema_and_event_types_are_declared():
    assert SCHEMA == "rf.task.event.v1"
    required = {
        "task.started",
        "tool.started",
        "tool.finished",
        "artifact.created",
        "task.completed",
        "approval.requested",
        "approval.granted",
        "approval.denied",
        "task.cancelled",
        "task.paused",
        "token.usage",
    }
    assert required <= set(EVENT_TYPES)
    assert not required & set(DROPPED_EVENT_TYPES)


def test_message_event_payload_is_flat():
    events = map_event("task_abc", 0, _message_event("hello world"))
    assert len(events) == 1
    event = events[0]
    assert event.type == "agent.message"
    payload = event.payload
    # the P0-B smoke run produced a nested {"text": {"text": ...}} payload; it must
    # stay flat from here on
    assert isinstance(payload["text"], str)
    assert payload["text"] == "hello world"
    assert payload["sender"] == "agent"


def test_user_message_is_task_input():
    events = map_event("task_abc", 0, _message_event("do the thing", sender="user"))
    assert [e.type for e in events] == ["task.input"]


def test_to_json_matches_contract_shape():
    event = map_event("task_abc", 7, _message_event("x"))[0]
    record = event.to_json()
    assert set(record) == {"schema", "task_id", "seq", "ts", "type", "source", "payload"}
    assert record["schema"] == SCHEMA
    assert record["source"]["runtime"] == "openhands"
    # the recorder re-sequences when it persists, so mapping keeps the caller's value
    assert record["seq"] == 7


REAL_LOGS = sorted((ROOT / "workspaces").glob("p0b-*/execution.log"))


@pytest.mark.parametrize("log", REAL_LOGS or [None], ids=[p.parent.name for p in REAL_LOGS] or ["none"])
def test_real_execution_log_is_well_formed(log: Path | None):
    """Every log a live run wrote must be valid, gapless and contract-compliant."""
    if log is None:
        pytest.skip("no live run has been recorded yet")
    records = []
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        records.append(json.loads(line))
    assert records, f"{log} is empty"
    assert [r["seq"] for r in records] == list(range(1, len(records) + 1))
    assert {r["schema"] for r in records} == {SCHEMA}
    unknown = {r["type"] for r in records} - set(EVENT_TYPES)
    assert not unknown, f"undocumented event types in {log}: {unknown}"
    assert records[0]["type"] == "task.created", "a log must open with task.created"
    first_task = records[0]["task_id"]
    assert isinstance(first_task, str) and first_task.startswith("task_")
    assert {r["task_id"] for r in records} == {first_task}, "one log carries exactly one task"
