"""RC11.2 - AgentRuntime production integration tests.

Offline contract tests. They use a real SQLite store and a fake adapter so the
full task/run/event lifecycle is exercised against real database rows, but no
real model provider is called. Real provider execution is verified separately
and reported on its own, never conflated with these.

``tmp_path`` is disabled in this workspace (see ``pytest.ini``), so the project's
``scratch`` fixture is used instead.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest

from runtime.adapters.openhands.agent_runtime import OpenHandsAgentRuntime
from runtime.harness.agent_runner import AgentRunner
from runtime.harness.dag_scheduler import DagScheduler
from runtime.harness.runtime_adapter import (
    AgentRuntime,
    ExecutionContext,
    RuntimeError_,
    RuntimeRegistry,
)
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

    def __init__(
        self,
        config: Any,
        recorder: Any,
        task_id: str,
        gate: threading.Event | None = None,
    ) -> None:
        self.config = config
        self.recorder = recorder
        self.task_id = task_id
        self.built = False
        self.prompts: list[str] = []
        self.closed = False
        self.interrupted = False
        # When a gate is supplied the turn stays live until the test releases it,
        # so cancel/resume races are deterministic instead of timing-dependent.
        self.gate = gate

    def build(self) -> "FakeAdapter":
        self.built = True
        return self

    def run_prompt(self, prompt: str) -> None:
        if self.gate is not None:
            self.gate.wait(15.0)
        self.prompts.append(prompt)
        (Path(self.config.workspace) / "notes.md").write_text(
            "# Fake Deliverable\n\n"
            "This document is produced by the offline test adapter so the real "
            "deliverable verification path can be exercised against a real file.\n",
            encoding="utf-8",
        )

    def is_waiting_for_confirmation(self) -> bool:
        return False

    def status(self) -> str:
        return "running"

    def interrupt(self) -> None:
        self.interrupted = True

    def close(self) -> dict[str, Any]:
        self.closed = True
        return {}


def _make_store(base: Path) -> Store:
    return Store(base / "rf.db")


def _make_project(store: Store, base: Path) -> dict[str, Any]:
    root = base / "project"
    root.mkdir(parents=True, exist_ok=True)
    return store.add_project("probe", str(root))


def _make_runner(store: Store) -> AgentRunner:
    return AgentRunner(
        store,
        provider_factory=lambda: FakeProvider(),
        adapter_factory=lambda config, recorder, task_id: FakeAdapter(config, recorder, task_id),
    )


def _wait_terminal(store: Store, task_id: str, timeout: float = 15.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        task = store.get_task(task_id)
        if task.get("state") in TERMINAL:
            return task
        time.sleep(0.1)
    raise AssertionError(f"task {task_id} never reached a terminal state: {store.get_task(task_id)}")


def _context(project: dict[str, Any], runtime_type: str = "openhands") -> ExecutionContext:
    root = Path(project["root"])
    return ExecutionContext(
        project_id=project["project_id"],
        title="runtime probe",
        prompt="do the work",
        runtime_type=runtime_type,
        workspace=str(root),
        project_root=str(root),
        expected_output_files=["notes.md"],
    )


@pytest.fixture()
def harness(scratch: Path):
    store = _make_store(scratch)
    runner = _make_runner(store)
    runtime = OpenHandsAgentRuntime(runner, store=store)
    project = _make_project(store, scratch)
    return store, runner, runtime, project


# ------------------------------------------------------------------ contract

def test_openhands_runtime_satisfies_agent_runtime_protocol() -> None:
    assert isinstance(OpenHandsAgentRuntime, AgentRuntime)


def test_runtime_contract_exposes_every_required_operation() -> None:
    required = {"start", "resume", "cancel", "status", "events", "checkpoint", "health"}
    present = {name for name in dir(AgentRuntime) if not name.startswith("_")}
    assert required.issubset(present)


# ---------------------------------------------------------------- registry

def test_registry_selects_default_and_records_audit_trail() -> None:
    calls: list[str] = []
    registry = RuntimeRegistry(default="openhands")
    registry.register("openhands", lambda: calls.append("openhands") or object())
    adapter = registry.create()
    assert adapter is not None
    assert calls == ["openhands"]
    assert registry.selections[-1]["selected"] == "openhands"


def test_registry_supports_explicit_runtime_switch() -> None:
    created: list[str] = []
    registry = RuntimeRegistry(default="openhands")
    registry.register("openhands", lambda: created.append("openhands"))
    registry.register("dsh", lambda: created.append("dsh"))
    registry.create("dsh")
    assert created == ["dsh"]
    assert registry.selections[-1]["requested"] == "dsh"
    assert registry.names() == ("openhands", "dsh")


def test_registry_refuses_unknown_runtime_rather_than_silent_fallback() -> None:
    registry = RuntimeRegistry(default="openhands")
    registry.register("openhands", lambda: object())
    with pytest.raises(RuntimeError_):
        registry.select("dsh")
    with pytest.raises(RuntimeError_):
        registry.create("dsh")


def test_registry_propagates_runtime_initialization_failure() -> None:
    def broken() -> Any:
        raise RuntimeError_("adapter could not start")

    registry = RuntimeRegistry(default="openhands")
    registry.register("openhands", broken)
    with pytest.raises(RuntimeError_, match="could not start"):
        registry.create("openhands")


# ------------------------------------------------------ real store execution

def test_runtime_start_creates_real_task_run_and_events(harness) -> None:
    store, _runner, runtime, project = harness
    handle = runtime.start(_context(project))

    assert handle.accepted is True
    assert handle.task_id and handle.run_id

    task = store.get_task(handle.task_id)
    assert task["title"] == "runtime probe"
    run = store.get_run(handle.run_id)
    assert run["task_id"] == handle.task_id
    assert run["state"] == "running"

    finished = _wait_terminal(store, handle.task_id)
    assert finished["state"] == "completed"

    events = store.events_page(handle.task_id, limit=500)
    types = {row["type"] for row in events}
    assert {"task.created", "task.started", "task.completed"} <= types


def test_runtime_handle_ids_match_real_store_rows(harness) -> None:
    store, _runner, runtime, project = harness
    handle = runtime.start(_context(project))
    assert store.get_task(handle.task_id)["project_id"] == project["project_id"]
    run = store.get_run(handle.run_id)
    assert run["task_id"] == handle.task_id
    assert int(run["attempt"]) >= 1
    inputs = [
        row
        for row in store.events_page(handle.task_id, limit=500)
        if row["type"] == "task.input"
    ]
    assert inputs and inputs[0]["payload"]["text"] == "do the work"
    assert handle.runtime_type == "openhands"


def test_runtime_session_id_is_derived_from_real_ids_not_invented(harness) -> None:
    store, _runner, runtime, project = harness
    handle = runtime.start(_context(project))
    assert handle.runtime_session_id
    assert handle.runtime_session_id.endswith(handle.run_id)


def test_runtime_status_reads_real_store_state(harness) -> None:
    store, _runner, runtime, project = harness
    handle = runtime.start(_context(project))
    _wait_terminal(store, handle.task_id)

    status = runtime.status(handle.run_id)
    assert status.run_id == handle.run_id
    assert status.task_id == handle.task_id
    assert status.state == "completed"


def test_runtime_events_read_real_events_after_seq(harness) -> None:
    store, _runner, runtime, project = harness
    handle = runtime.start(_context(project))
    _wait_terminal(store, handle.task_id)

    rows = store.events_page(handle.task_id, limit=500)
    assert rows
    first = rows[0]
    events = runtime.events(handle.task_id, after_seq=first["seq"])
    assert [event.seq for event in events] == [row["seq"] for row in rows[1:]]
    assert all(event.type for event in events)


def test_runtime_checkpoint_reports_unavailable_honestly(harness) -> None:
    _store, _runner, runtime, _project = harness
    checkpoint = runtime.checkpoint("any-task")
    assert checkpoint["available"] is False
    assert checkpoint["reason"]
    # No checkpoint exists for this task, so the runtime reports an explicit
    # unavailable marker rather than fabricating a checkpoint id.
    assert "checkpoint" in checkpoint["reason"]


def test_runtime_resume_refuses_without_durable_checkpoints(harness) -> None:
    _store, _runner, runtime, _project = harness
    with pytest.raises(RuntimeError_):
        runtime.resume("some-task")


def test_runtime_cancel_marks_real_task_state(scratch: Path) -> None:
    """Cancel needs a genuinely live run: an instantly-finishing fake turn made
    this fail on faster hosts, where the run was already terminal and ``cancel``
    correctly refused a dead run."""
    store = _make_store(scratch)
    gate = threading.Event()
    runner = AgentRunner(
        store,
        provider_factory=lambda: FakeProvider(),
        adapter_factory=lambda config, recorder, task_id: FakeAdapter(
            config, recorder, task_id, gate=gate
        ),
    )
    runtime = OpenHandsAgentRuntime(runner, store=store)
    project = _make_project(store, scratch)
    try:
        handle = runtime.start(_context(project))
        deadline = time.time() + 10.0
        while time.time() < deadline:
            if store.get_task(handle.task_id)["state"] == "running":
                break
            time.sleep(0.05)
        status = runtime.cancel(handle.run_id, reason="probe cancel")
        assert status.state == "cancelling"
        assert store.get_task(handle.task_id)["state"] == "cancelling"
    finally:
        gate.set()
        runner.shutdown()


def test_runtime_health_reports_real_runner(harness) -> None:
    _store, _runner, runtime, _project = harness
    health = runtime.health()
    assert health.runtime_type == "openhands"
    assert health.available is True
    assert health.detail


def test_runtime_start_rejects_bad_context(harness) -> None:
    _store, _runner, runtime, project = harness
    context = _context(project)
    context.project_id = ""
    with pytest.raises(RuntimeError_):
        runtime.start(context)


# ------------------------------------------------------- DAG runtime wiring

def _dag_rt(project: dict[str, Any], root: Path) -> dict[str, Any]:
    return {
        "project_id": project["project_id"],
        "dag_id": "dag-probe",
        "project_root": str(root),
        "nodes": {
            "n1": {
                "title": "Node one",
                "agent": "research-planner",
                "prompt": "plan the work",
                "work_dir": str(root),
                "timeout_seconds": 30,
                "max_iterations": 1,
                "max_attempts": 1,
                "expected_output_files": ["notes.md"],
                "depends_on": [],
            }
        },
    }


def test_dag_dispatch_routes_through_bound_runtime(harness) -> None:
    store, runner, runtime, project = harness
    dag = DagScheduler(store, runner)
    dag.bind_runtime(runtime)

    result = dag._dispatch_node(_dag_rt(project, Path(project["root"])), "n1")

    assert result["taskId"]
    assert result["runId"]
    assert result["runtimeType"] == "openhands"
    assert store.get_task(result["taskId"])["project_id"] == project["project_id"]
    assert store.get_run(result["runId"])["task_id"] == result["taskId"]
    _wait_terminal(store, result["taskId"])


def test_dag_dispatch_keeps_direct_runner_path_when_no_runtime(harness) -> None:
    store, runner, _runtime, project = harness
    dag = DagScheduler(store, runner)
    assert dag.runtime is None
    result = dag._dispatch_node(_dag_rt(project, Path(project["root"])), "n1")

    assert result["taskId"] and result["runId"]
    assert store.get_task(result["taskId"])["project_id"] == project["project_id"]


def test_dag_cancel_routes_through_bound_runtime(scratch: Path) -> None:
    """Cancel must go through the bound runtime while the run is genuinely live.

    The turn is held open by an explicit gate: an instantly-finishing fake adapter
    made this assertion timing-dependent (the run was already terminal on faster
    hosts, so ``cancel`` correctly reported it as no longer live).
    """
    store = _make_store(scratch)
    gate = threading.Event()
    runner = AgentRunner(
        store,
        provider_factory=lambda: FakeProvider(),
        adapter_factory=lambda config, recorder, task_id: FakeAdapter(
            config, recorder, task_id, gate=gate
        ),
    )
    runtime = OpenHandsAgentRuntime(runner, store=store)
    project = _make_project(store, scratch)
    dag = DagScheduler(store, runner)
    dag.bind_runtime(runtime)
    try:
        result = dag._dispatch_node(_dag_rt(project, Path(project["root"])), "n1")
        deadline = time.time() + 10.0
        while time.time() < deadline:
            if store.get_task(result["taskId"])["state"] == "running":
                break
            time.sleep(0.05)
        dag._cancel_node_run(result["runId"], reason="probe")
        assert store.get_task(result["taskId"])["state"] == "cancelling"
    finally:
        gate.set()
        runner.shutdown()


# ------------------------------------------------------- Sidecar wiring

def test_sidecar_binds_runtime_into_dag_and_registry(scratch: Path) -> None:
    from runtime.sidecar.server import Sidecar

    store = _make_store(scratch)
    sidecar = Sidecar(
        root=scratch, store=store, token="t" * 64, projects_root=scratch / "projects"
    )

    assert isinstance(sidecar.runtime, AgentRuntime)
    assert isinstance(sidecar.runtime, OpenHandsAgentRuntime)
    assert sidecar.runtime_registry.names() == ("openhands",)
    assert sidecar.dag.runtime is sidecar.runtime
    assert sidecar.runtime_registry.selections[-1]["selected"] == "openhands"
