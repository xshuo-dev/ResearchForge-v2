"""RC11.5 - OpenHands runtime recovery from real durable checkpoints.

Offline contract tests. They build a real SQLite store, drive the durable
engine to write a real verified checkpoint, then ask the OpenHands
``AgentRuntime`` to resume. The underlying ``AgentRunner`` is a fake adapter so
no model provider is called, but every checkpoint, event and task row is a real
database row.

Real model execution through the runtime is NOT VERIFIED here and is not claimed.
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest

from runtime.adapters.openhands.agent_runtime import OpenHandsAgentRuntime
from runtime.harness.agent_runner import AgentRunner
from runtime.harness.durable import DurableState, DurableTaskEngine
from runtime.harness.runtime_adapter import ExecutionContext, RuntimeError_
from runtime.sidecar.store import Store

TERMINAL = {"completed", "failed", "cancelled", "cancelling", "interrupted"}


class FakeProvider:
    name = "fake-provider"
    model = "fake-model"
    base_url = "http://127.0.0.1:1"

    def require_key(self) -> str:
        return "fake-key"


class FakeAdapter:
    """Minimal adapter that performs the real lifecycle without a model call."""

    def __init__(self, config: Any, recorder: Any, task_id: str) -> None:
        self.config = config
        self.recorder = recorder
        self.task_id = task_id
        self.prompts: list[str] = []
        self.closed = False

    def build(self) -> "FakeAdapter":
        return self

    def run_prompt(self, prompt: str) -> None:
        self.prompts.append(prompt)

    def is_waiting_for_confirmation(self) -> bool:
        return False

    def status(self) -> str:
        return "running"

    def interrupt(self) -> None:
        pass

    def close(self) -> dict[str, Any]:
        self.closed = True
        return {}


@pytest.fixture()
def recovery(scratch: Path):
    store = Store(scratch / "rf.db")
    try:
        runner = AgentRunner(
            store,
            provider_factory=lambda: FakeProvider(),
            adapter_factory=lambda config, recorder, task_id: FakeAdapter(config, recorder, task_id),
        )
        runtime = OpenHandsAgentRuntime(runner, store=store)
        engine = DurableTaskEngine(store, worker_id="runtime-test")
        root = scratch / "project"
        root.mkdir(parents=True, exist_ok=True)
        project = store.add_project("recovery", str(root))
        yield store, runtime, engine, project, runner
    finally:
        # The runner spawns worker/watchdog background threads that write to the
        # store. Shut them down and join them BEFORE the SQLite connection is
        # closed; closing first lets a late writer hit a closed native handle and
        # crash the process (RC11.2 watchdog stability fix).
        runner.shutdown("recovery fixture teardown")
        store.close()


def _checkpointed_task(
    engine: DurableTaskEngine, project: dict[str, Any], task_id: str, *, payload: dict[str, Any] | None = None
) -> None:
    """Drive a task to a real verified checkpoint."""
    engine.register(project["project_id"], "recovery", task_id=task_id)
    engine.transition(task_id, DurableState.QUEUED)
    engine.acquire(task_id)
    engine.transition(task_id, DurableState.RUNNING)
    engine.write_checkpoint(task_id, payload=payload if payload is not None else {"stage": "halfway"})


def test_checkpoint_reports_real_verified_checkpoint(recovery) -> None:
    store, runtime, engine, project, _runner = recovery
    _checkpointed_task(engine, project, "task_cp")
    info = runtime.checkpoint("task_cp")
    assert info["available"] is True
    assert info["verified"] is True
    assert info["checkpoint_id"]
    assert info["durable_state"] == DurableState.CHECKPOINTED.value


def test_checkpoint_reports_unavailable_when_none(recovery) -> None:
    _store, runtime, engine, project, _runner = recovery
    engine.register(project["project_id"], "t", task_id="task_none")
    info = runtime.checkpoint("task_none")
    assert info["available"] is False
    assert info["reason"]


def test_resume_continues_from_verified_checkpoint(recovery) -> None:
    store, runtime, engine, project, _runner = recovery
    _checkpointed_task(engine, project, "task_rec")
    # Simulate a crash: interrupt the task without a terminal state.
    engine.transition("task_rec", DurableState.INTERRUPTED)

    handle = runtime.resume(
        "task_rec",
        resume_context={
            "prompt": "continue the research",
            "project_id": project["project_id"],
            "title": "recovery probe",
            "workspace": str(Path(project["root"])),
        },
    )
    # The handle carries the real verified checkpoint id, not a fabricated one.
    assert handle.checkpoint_id
    assert handle.accepted is True
    assert handle.attempt >= 1
    # The durable state machine really advanced to RUNNING.
    assert engine.state("task_rec") == DurableState.RUNNING


def test_resume_refuses_without_checkpoint(recovery) -> None:
    _store, runtime, engine, project, _runner = recovery
    engine.register(project["project_id"], "t", task_id="task_nocp")
    engine.transition("task_nocp", DurableState.QUEUED)
    with pytest.raises(RuntimeError_) as caught:
        runtime.resume("task_nocp", resume_context={"prompt": "x", "project_id": project["project_id"]})
    assert "checkpoint" in str(caught.value).lower()


def test_resume_refuses_for_unknown_task(recovery) -> None:
    _store, runtime, _engine, _project, _runner = recovery
    with pytest.raises(RuntimeError_):
        runtime.resume("task_missing", resume_context={"prompt": "x"})


def test_resume_refuses_for_terminal_task(recovery) -> None:
    _store, runtime, engine, project, _runner = recovery
    _checkpointed_task(engine, project, "task_done")
    engine.transition("task_done", DurableState.SUCCEEDED)
    with pytest.raises(RuntimeError_) as caught:
        runtime.resume("task_done", resume_context={"prompt": "x", "project_id": project["project_id"]})
    assert "not recoverable" in str(caught.value)


def test_resume_refuses_when_checkpoint_tampered(recovery) -> None:
    store, runtime, engine, project, _runner = recovery
    _checkpointed_task(engine, project, "task_tamper")
    engine.transition("task_tamper", DurableState.INTERRUPTED)
    # Tamper with the checkpoint digest so verification must fail.
    store.conn.execute(
        "UPDATE task_checkpoints SET sha256 = ? WHERE task_id = ?",
        ("deadbeef", "task_tamper"),
    )
    store.conn.commit()
    with pytest.raises(RuntimeError_) as caught:
        runtime.resume(
            "task_tamper",
            resume_context={"prompt": "x", "project_id": project["project_id"]},
        )
    # Tampering the digest means there is no longer a verified checkpoint, so
    # recovery must refuse rather than continue from corrupt state.
    assert "verified" in str(caught.value).lower()


def test_resume_requires_a_prompt(recovery) -> None:
    _store, runtime, engine, project, _runner = recovery
    _checkpointed_task(engine, project, "task_noprompt")
    engine.transition("task_noprompt", DurableState.INTERRUPTED)
    with pytest.raises(RuntimeError_) as caught:
        runtime.resume("task_noprompt", resume_context={"project_id": project["project_id"]})
    assert "prompt" in str(caught.value).lower()
