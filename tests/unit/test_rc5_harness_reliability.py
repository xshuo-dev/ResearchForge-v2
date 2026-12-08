"""RC5.1 harness reliability: failure propagation, output integrity, isolation.

Offline unit tests for the DAG scheduler, the OpenHands adapter failure mapping,
and the store's terminal-state guarantees. They use a real SQLite Store and a
scripted fake agent runner (never a live model) so they run without credentials.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable

import pytest

from runtime.adapters.openhands.adapter import (
    AdapterConfig,
    AgentTurnFailed,
    OpenHandsRuntimeAdapter,
)
from runtime.harness.dag_scheduler import (
    COMPLETED,
    FAILED,
    DagNode,
    DagScheduler,
)
from runtime.sidecar.store import Store


# --------------------------------------------------------------------------- helpers
def _store(scratch: Path) -> Store:
    return Store(scratch / "db")


class FakeAgentRunner:
    """A scripted stand-in for AgentRunner with the same start/cancel contract.

    ``script`` is called once per ``start()`` with the task id, the expected
    output files and the node's private workspace. It sets the task state and
    writes any files it wants, which is exactly what the real runner's
    verification step inspects.
    """

    def __init__(self, store: Store, script: Callable[..., None]) -> None:
        self.store = store
        self.script = script
        self.calls: list[dict[str, Any]] = []
        self.starts = threading.Lock()

    def start(
        self,
        project_id: str,
        title: str,
        prompt: str,
        *,
        approval_mode: str = "auto",
        max_iterations: int = 8,
        timeout_seconds: int = 900,
        expected_output_files=None,
        workspace_dir=None,
        enforce_write_scope: bool = False,
        dag_id: str = "",
        agent_name: str = "",
    ) -> dict[str, Any]:
        with self.starts:
            self.calls.append(
                {
                    "project_id": project_id,
                    "title": title,
                    "prompt": prompt,
                    "expected_output_files": list(expected_output_files or []),
                    "workspace_dir": workspace_dir,
                    "enforce_write_scope": enforce_write_scope,
                }
            )
            index = len(self.calls)
        task = self.store.add_task(project_id, title, kind="agent")
        attempt = self.store.next_attempt(task["task_id"])
        run = self.store.add_run(task["task_id"], attempt, prompt, str(workspace_dir), state="running")
        self.store.set_task_state(task["task_id"], "running")
        self.script(
            call_index=index,
            task_id=task["task_id"],
            expected_output_files=list(expected_output_files or []),
            workspace_dir=Path(workspace_dir) if workspace_dir else None,
            prompt=prompt,
        )
        return {
            "taskId": task["task_id"],
            "runId": run["run_id"],
            "state": "running",
            "workspace": str(workspace_dir) if workspace_dir else "",
            "expectedOutputFiles": list(expected_output_files or []),
        }

    def cancel(self, run_id: str, reason: str = "cancel") -> dict[str, Any]:
        return {"runId": run_id, "cancelled": True, "state": "cancelling"}


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _valid_md(name: str) -> str:
    return f"# {name}\n\nThis is a substantive deliverable with enough meaningful content to pass verification.\n"


def _wait_terminal(scheduler: DagScheduler, dag_id: str, timeout: float = 15.0) -> dict[str, Any]:
    from runtime.sidecar.store import TERMINAL_DAG_STATES

    deadline = time.time() + timeout
    while time.time() < deadline:
        run = scheduler.get_run(dag_id)
        if run["dag"]["state"] in TERMINAL_DAG_STATES:
            return run
        time.sleep(0.05)
    raise AssertionError("DAG did not reach a terminal state in time")


def _node(state: dict[str, Any], nid: str) -> dict[str, Any]:
    return next(n for n in state["nodes"] if n["node_id"] == nid)


def _event_types(store: Store, task_id: str) -> list[str]:
    return [ev["type"] for ev in store.events_page(task_id, since_seq=0, limit=1000)]


# --------------------------------------------------------------------------- adapter
def test_max_iterations_reached_maps_to_agent_turn_failed(scratch: Path) -> None:
    """The SDK returns normally on a run-limit; the adapter must raise, not succeed."""

    class _Status:
        value = "error"

    class _FakeState:
        execution_status = _Status()

    class _FakeConversation:
        state = _FakeState()

        def send_message(self, _prompt: str) -> None:
            pass

        def run(self) -> None:
            pass

        def set_confirmation_policy(self, _policy: Any) -> None:
            pass

        def close(self) -> None:
            pass

        def interrupt(self) -> None:
            pass

    config = AdapterConfig(
        workspace=scratch,
        model="openai/test",
        base_url="http://localhost",
        api_key="k",
    )
    adapter = OpenHandsRuntimeAdapter(config, recorder=None, task_id="task_x")

    # The SDK sets execution_status=error and fires a ConversationErrorEvent from
    # inside run(); the adapter records that event as ``_last_error``.
    class _RunLimitConversation(_FakeConversation):
        def run(self) -> None:
            adapter._last_error = {
                "code": "MaxIterationsReached",
                "detail": "Agent reached maximum iterations limit (8).",
            }

    adapter.conversation = _RunLimitConversation()
    with pytest.raises(AgentTurnFailed) as excinfo:
        adapter.run_prompt("do the thing")
    assert excinfo.value.code == "MaxIterationsReached"
    assert "maximum iterations" in excinfo.value.detail


# --------------------------------------------------------------------------- failure propagation
def test_max_iterations_failure_propagates_to_dag_node_failed(scratch: Path) -> None:
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    Path(project["root"]).mkdir(parents=True, exist_ok=True)

    def script(**_kwargs: Any) -> None:
        store.set_task_state(_kwargs["task_id"], "failed", error="MaxIterationsReached: reached the limit")
        store.append_events(
            [
                {
                    "task_id": _kwargs["task_id"],
                    "run_id": "",
                    "type": "task.failed",
                    "payload": {
                        "error": "MaxIterationsReached: reached the limit",
                        "errorType": "MaxIterationsReached",
                        "classification": "agent_action",
                        "traceback": "Traceback: run limit",
                    },
                }
            ]
        )

    runner = FakeAgentRunner(store, script)
    scheduler = DagScheduler(store, runner)
    result = scheduler.start_run(
        project["project_id"],
        "goal",
        [DagNode(node_id="a", title="A", agent="literature-agent", max_attempts=1)],
    )
    run = _wait_terminal(scheduler, result["dagId"])
    node = _node(run, "a")

    assert node["state"] == FAILED
    assert node["error_type"] == "MaxIterationsReached"
    assert "MaxIterationsReached" in (node["error"] or "")
    assert run["dag"]["state"] == "failed"
    types = _event_types(store, run["dag"]["coord_task_id"])
    assert "agent.failed" in types
    assert "dag.failed" in types
    assert "agent.completed" not in types
    scheduler.shutdown()
    store.close()


def test_tool_call_failure_is_recorded_and_propagates(scratch: Path) -> None:
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    Path(project["root"]).mkdir(parents=True, exist_ok=True)

    def script(**kwargs: Any) -> None:
        store.set_task_state(kwargs["task_id"], "failed", error="command exited with code 2")
        store.append_events(
            [
                {
                    "task_id": kwargs["task_id"],
                    "run_id": "",
                    "type": "task.failed",
                    "payload": {
                        "error": "command exited with code 2",
                        "errorType": "ToolError",
                        "classification": "transient",
                        "traceback": "Traceback: command failed",
                    },
                }
            ]
        )

    runner = FakeAgentRunner(store, script)
    scheduler = DagScheduler(store, runner)
    result = scheduler.start_run(
        project["project_id"], "goal", [DagNode(node_id="a", title="A", agent="data-agent", max_attempts=1)]
    )
    run = _wait_terminal(scheduler, result["dagId"])
    node = _node(run, "a")
    assert node["state"] == FAILED
    assert node["error_type"] == "ToolError"
    assert "code 2" in (node["error"] or "")
    assert node["error_traceback"] == "Traceback: command failed"
    scheduler.shutdown()
    store.close()


def test_retry_succeeds_after_first_failure(scratch: Path) -> None:
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    Path(project["root"]).mkdir(parents=True, exist_ok=True)

    def script(**kwargs: Any) -> None:
        if kwargs["call_index"] == 1:
            store.set_task_state(kwargs["task_id"], "failed", error="first attempt failed")
        else:
            _write_text(Path(kwargs["workspace_dir"]) / "data_plan.md", _valid_md("data_plan"))
            store.set_task_state(kwargs["task_id"], "completed")

    runner = FakeAgentRunner(store, script)
    scheduler = DagScheduler(store, runner)
    result = scheduler.start_run(
        project["project_id"],
        "goal",
        [DagNode(node_id="d", title="Data", agent="data-agent", max_attempts=2, backoff_seconds=0)],
    )
    run = _wait_terminal(scheduler, result["dagId"])
    node = _node(run, "d")

    assert node["state"] == COMPLETED
    assert node["attempts"] == 2
    assert node["output_file"].endswith("data_plan.md")
    types = _event_types(store, run["dag"]["coord_task_id"])
    assert "task.retrying" in types
    assert "dag.completed" in types
    scheduler.shutdown()
    store.close()


def test_retry_exhausted_marks_node_failed(scratch: Path) -> None:
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    Path(project["root"]).mkdir(parents=True, exist_ok=True)

    def script(**kwargs: Any) -> None:
        store.set_task_state(kwargs["task_id"], "failed", error="always fails")

    runner = FakeAgentRunner(store, script)
    scheduler = DagScheduler(store, runner)
    result = scheduler.start_run(
        project["project_id"],
        "goal",
        [DagNode(node_id="d", title="Data", agent="data-agent", max_attempts=2, backoff_seconds=0)],
    )
    run = _wait_terminal(scheduler, result["dagId"])
    node = _node(run, "d")

    assert node["state"] == FAILED
    assert node["attempts"] == 2
    assert run["dag"]["state"] == "failed"
    assert len(runner.calls) == 2
    scheduler.shutdown()
    store.close()


def test_dependency_failure_blocks_and_fails_downstream(scratch: Path) -> None:
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    Path(project["root"]).mkdir(parents=True, exist_ok=True)

    def script(**kwargs: Any) -> None:
        if kwargs["call_index"] == 1:
            store.set_task_state(kwargs["task_id"], "failed", error="boom")
        else:
            _write_text(Path(kwargs["workspace_dir"]) / "paper_outline.md", _valid_md("paper_outline"))
            store.set_task_state(kwargs["task_id"], "completed")

    runner = FakeAgentRunner(store, script)
    scheduler = DagScheduler(store, runner)
    result = scheduler.start_run(
        project["project_id"],
        "goal",
        [
            DagNode(node_id="lit", title="Lit", agent="literature-agent", max_attempts=1),
            DagNode(
                node_id="out",
                title="Outline",
                agent="outline-agent",
                depends_on=["lit"],
                max_attempts=1,
            ),
        ],
    )
    run = _wait_terminal(scheduler, result["dagId"])
    lit = _node(run, "lit")
    out = _node(run, "out")

    assert lit["state"] == FAILED
    assert out["state"] == FAILED
    assert out["error_type"] == "DependencyFailed"
    assert "dependency failed" in (out["error"] or "")
    assert out["task_id"] is None
    assert len(runner.calls) == 1
    assert run["dag"]["state"] == "failed"
    scheduler.shutdown()
    store.close()


# --------------------------------------------------------------------------- output integrity
def test_missing_output_file_fails_the_node(scratch: Path) -> None:
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    Path(project["root"]).mkdir(parents=True, exist_ok=True)

    def script(**kwargs: Any) -> None:
        store.set_task_state(kwargs["task_id"], "completed")

    runner = FakeAgentRunner(store, script)
    scheduler = DagScheduler(store, runner)
    result = scheduler.start_run(
        project["project_id"],
        "goal",
        [DagNode(node_id="m", title="Method", agent="methodology-agent", max_attempts=1)],
    )
    run = _wait_terminal(scheduler, result["dagId"])
    node = _node(run, "m")

    assert node["state"] == FAILED
    assert node["error_type"] == "OutputMissing"
    assert "not found" in (node["error"] or "")
    types = _event_types(store, run["dag"]["coord_task_id"])
    assert "artifact.missing" in types
    assert "agent.completed" not in types
    scheduler.shutdown()
    store.close()


def test_empty_output_file_fails_the_node(scratch: Path) -> None:
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    Path(project["root"]).mkdir(parents=True, exist_ok=True)

    def script(**kwargs: Any) -> None:
        _write_text(Path(kwargs["workspace_dir"]) / "methodology.md", "")
        store.set_task_state(kwargs["task_id"], "completed")

    runner = FakeAgentRunner(store, script)
    scheduler = DagScheduler(store, runner)
    result = scheduler.start_run(
        project["project_id"],
        "goal",
        [DagNode(node_id="m", title="Method", agent="methodology-agent", max_attempts=1)],
    )
    run = _wait_terminal(scheduler, result["dagId"])
    node = _node(run, "m")

    assert node["state"] == FAILED
    assert node["error_type"] == "OutputInvalid"
    types = _event_types(store, run["dag"]["coord_task_id"])
    assert "artifact.rejected" in types
    scheduler.shutdown()
    store.close()


def test_placeholder_output_file_fails_the_node(scratch: Path) -> None:
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    Path(project["root"]).mkdir(parents=True, exist_ok=True)

    def script(**kwargs: Any) -> None:
        _write_text(Path(kwargs["workspace_dir"]) / "methodology.md", "TODO: fill in later\n")
        store.set_task_state(kwargs["task_id"], "completed")

    runner = FakeAgentRunner(store, script)
    scheduler = DagScheduler(store, runner)
    result = scheduler.start_run(
        project["project_id"],
        "goal",
        [DagNode(node_id="m", title="Method", agent="methodology-agent", max_attempts=1)],
    )
    run = _wait_terminal(scheduler, result["dagId"])
    node = _node(run, "m")
    assert node["state"] == FAILED
    assert node["error_type"] == "OutputInvalid"
    scheduler.shutdown()
    store.close()


def test_wrong_output_path_is_not_accepted(scratch: Path) -> None:
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    Path(project["root"]).mkdir(parents=True, exist_ok=True)

    def script(**kwargs: Any) -> None:
        _write_text(Path(kwargs["workspace_dir"]) / "notes.md", _valid_md("notes"))
        store.set_task_state(kwargs["task_id"], "completed")

    runner = FakeAgentRunner(store, script)
    scheduler = DagScheduler(store, runner)
    result = scheduler.start_run(
        project["project_id"],
        "goal",
        [DagNode(node_id="m", title="Method", agent="methodology-agent", max_attempts=1)],
    )
    run = _wait_terminal(scheduler, result["dagId"])
    node = _node(run, "m")
    assert node["state"] == FAILED
    assert node["error_type"] == "OutputMissing"
    scheduler.shutdown()
    store.close()


def test_another_agents_file_cannot_be_claimed(scratch: Path) -> None:
    """A deliverable in a sibling agent's tree must not satisfy this node."""
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    root = Path(project["root"])
    root.mkdir(parents=True, exist_ok=True)
    _write_text(root / "methodology.md", _valid_md("methodology"))

    def script(**kwargs: Any) -> None:
        store.set_task_state(kwargs["task_id"], "completed")

    runner = FakeAgentRunner(store, script)
    scheduler = DagScheduler(store, runner)
    result = scheduler.start_run(
        project["project_id"],
        "goal",
        [DagNode(node_id="m", title="Method", agent="methodology-agent", max_attempts=1)],
    )
    run = _wait_terminal(scheduler, result["dagId"])
    node = _node(run, "m")
    assert node["state"] == FAILED
    assert node["error_type"] == "OutputMissing"
    scheduler.shutdown()
    store.close()


def test_successful_node_records_real_output_file_and_hash(scratch: Path) -> None:
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    Path(project["root"]).mkdir(parents=True, exist_ok=True)

    def script(**kwargs: Any) -> None:
        _write_text(Path(kwargs["workspace_dir"]) / "literature_review.md", _valid_md("literature_review"))
        store.set_task_state(kwargs["task_id"], "completed")

    runner = FakeAgentRunner(store, script)
    scheduler = DagScheduler(store, runner)
    result = scheduler.start_run(
        project["project_id"],
        "goal",
        [DagNode(node_id="lit", title="Lit", agent="literature-agent", max_attempts=1)],
    )
    run = _wait_terminal(scheduler, result["dagId"])
    node = _node(run, "lit")

    assert node["state"] == COMPLETED
    assert node["output_file"].endswith("literature_review.md")
    assert node["output_file"].startswith("workspace/agents/literature-agent/lit/")
    assert node["output_sha256"]
    assert node["output_bytes"] > 0
    assert run["dag"]["state"] == "completed"
    scheduler.shutdown()
    store.close()


# --------------------------------------------------------------------------- isolation
def test_two_agents_write_isolated_outputs_without_clobbering(scratch: Path) -> None:
    """Two same-named deliverables from parallel agents must each survive."""
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    Path(project["root"]).mkdir(parents=True, exist_ok=True)

    markers: dict[str, str] = {}
    lock = threading.Lock()

    def script(**kwargs: Any) -> None:
        marker = kwargs["task_id"]
        with lock:
            markers[marker] = "started"
        time.sleep(0.15)
        _write_text(Path(kwargs["workspace_dir"]) / "methodology.md", _valid_md(marker))
        with lock:
            markers[marker] = "done"
        store.set_task_state(kwargs["task_id"], "completed")

    runner = FakeAgentRunner(store, script)
    scheduler = DagScheduler(store, runner)
    result = scheduler.start_run(
        project["project_id"],
        "goal",
        [
            DagNode(node_id="n1", title="M1", agent="methodology-agent", max_attempts=1),
            DagNode(node_id="n2", title="M2", agent="methodology-agent", max_attempts=1),
        ],
    )
    run = _wait_terminal(scheduler, result["dagId"])
    n1 = _node(run, "n1")
    n2 = _node(run, "n2")

    assert n1["state"] == COMPLETED and n2["state"] == COMPLETED
    assert n1["output_file"] != n2["output_file"]
    assert n1["output_file"].endswith("methodology.md")
    assert n2["output_file"].endswith("methodology.md")
    assert n1["work_dir"] != n2["work_dir"]
    assert Path(n1["work_dir"]).is_dir() and Path(n2["work_dir"]).is_dir()
    assert (Path(n1["work_dir"]) / "methodology.md").exists()
    assert (Path(n2["work_dir"]) / "methodology.md").exists()
    assert run["dag"]["state"] == "completed"
    scheduler.shutdown()
    store.close()


def test_scheduler_passes_expected_outputs_and_private_workspace(scratch: Path) -> None:
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    Path(project["root"]).mkdir(parents=True, exist_ok=True)

    def script(**kwargs: Any) -> None:
        _write_text(Path(kwargs["workspace_dir"]) / "data_plan.md", _valid_md("data_plan"))
        store.set_task_state(kwargs["task_id"], "completed")

    runner = FakeAgentRunner(store, script)
    scheduler = DagScheduler(store, runner)
    result = scheduler.start_run(
        project["project_id"],
        "goal",
        [DagNode(node_id="d", title="Data", agent="data-agent", max_attempts=1)],
    )
    deadline = time.time() + 10
    while time.time() < deadline and not runner.calls:
        time.sleep(0.02)
    _wait_terminal(scheduler, result["dagId"])
    call = runner.calls[0]
    assert call["expected_output_files"] == ["data_plan.md"]
    assert call["workspace_dir"] is not None
    normalized = str(call["workspace_dir"]).replace("\\", "/")
    assert normalized.endswith("workspace/agents/data-agent/d")
    assert call["enforce_write_scope"] is True
    scheduler.shutdown()
    store.close()


# --------------------------------------------------------------------------- recovery
def test_failed_task_is_never_moved_to_completed(scratch: Path) -> None:
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    task = store.add_task(project["project_id"], "t")
    store.set_task_state(task["task_id"], "failed", error="boom")
    from runtime.sidecar.store import StoreError

    with pytest.raises(StoreError):
        store.set_task_state(task["task_id"], "completed")
    assert store.get_task(task["task_id"])["state"] == "failed"
    store.close()


def test_failed_dag_run_is_never_moved_to_completed(scratch: Path) -> None:
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    dag = store.add_dag_run(project["project_id"], "research", "failed", "goal")
    from runtime.sidecar.store import StoreError

    with pytest.raises(StoreError):
        store.set_dag_run_state(dag["dag_id"], "completed")
    assert store.get_dag_run(dag["dag_id"])["state"] == "failed"
    store.close()


def test_recovery_does_not_resurrect_failed_or_completed_nodes(scratch: Path) -> None:
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    coord = store.add_task(project["project_id"], "coord", kind="dag")
    dag = store.add_dag_run(project["project_id"], "research", "running", "goal", coord_task_id=coord["task_id"])
    store.upsert_dag_node(
        dag["dag_id"],
        {"node_id": "done", "agent": "literature-agent", "title": "done", "state": "completed"},
    )
    store.upsert_dag_node(
        dag["dag_id"],
        {"node_id": "broken", "agent": "data-agent", "title": "broken", "state": "failed", "error": "boom"},
    )
    store.upsert_dag_node(
        dag["dag_id"],
        {"node_id": "running", "agent": "methodology-agent", "title": "running", "state": "running"},
    )

    affected = store.recover_dags()
    assert affected == [dag["dag_id"]]

    nodes = {n["node_id"]: n for n in store.list_dag_nodes(dag["dag_id"])}
    assert nodes["done"]["state"] == "completed"
    assert nodes["broken"]["state"] == "failed"
    assert nodes["running"]["state"] == "interrupted"
    assert store.get_dag_run(dag["dag_id"])["state"] == "interrupted"
    store.close()


def test_reconcile_orphaned_runs_emits_dag_interrupted(scratch: Path) -> None:
    store = _store(scratch)
    project = store.add_project("p", str(scratch / "proj"))
    coord = store.add_task(project["project_id"], "coord", kind="dag")
    store.add_dag_run(
        project["project_id"], "research", "running", "goal", coord_task_id=coord["task_id"]
    )
    runner = FakeAgentRunner(store, lambda **_: None)
    scheduler = DagScheduler(store, runner)
    affected = scheduler.reconcile_orphaned_runs()
    assert len(affected) == 1
    types = _event_types(store, coord["task_id"])
    assert "dag.interrupted" in types
    assert store.get_task(coord["task_id"])["state"] == "interrupted"
    scheduler.shutdown()
    store.close()
