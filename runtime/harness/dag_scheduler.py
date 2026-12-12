"""ResearchForge DAG Task Scheduler and Research Director.

A real directed-acyclic-graph scheduler that dispatches specialized research
agents in parallel through the existing AgentRunner. Each DAG node is one real
agent turn: it gets its own task/run row, its own event stream, and its own tool
executions. Nodes whose dependencies are all satisfied run concurrently.

The Research Director turns a natural-language research goal into a DAG (via the
Harness Orchestrator), validates it, dispatches it, and aggregates the results.

Nothing here is mocked: every node is a real AgentRunner.start() call against the
real model provider and the real tools. A node that fails is retried per its
agent's retry policy; if retries are exhausted it is marked failed and its
downstream dependents are marked failed too (cancel propagation).
"""

from __future__ import annotations
import logging
import sys

from pathlib import Path
import threading
import time
import traceback
from dataclasses import dataclass, field
from typing import Any

from runtime.harness.agent_registry import get_registry
from runtime.harness import workspace_policy
from runtime.harness.orchestrator import HarnessOrchestrator
from runtime.harness.runtime_adapter import ExecutionContext

# ---- node states -----------------------------------------------------------
PENDING = "pending"
READY = "ready"
RUNNING = "running"
WAITING_DEPENDENCY = "waiting_dependency"
COMPLETED = "completed"
FAILED = "failed"
CANCELLED = "cancelled"
INTERRUPTED = "interrupted"
#: RETRYING is intentionally NOT a node state. A node that failed an attempt is
#: handed back to the scheduler loop as READY (its ``attempts`` counter is what
#: bounds the retry budget); a transient "retrying" state would be a dead state
#: no reader ever observes. The ``task.retrying`` *event* keeps that signal in
#: the stream, where it belongs.

TERMINAL_STATES = {COMPLETED, FAILED, CANCELLED, INTERRUPTED}
#: DAG run states that are final: once reached, no worker may write node state.
TERMINAL_DAG_STATES = {"completed", "partial", "failed", "cancelled", "interrupted"}
SUCCESS_STATES = {COMPLETED}



_log = logging.getLogger(__name__)
def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


@dataclass
class DagNode:
    node_id: str
    title: str
    agent: str
    depends_on: list[str] = field(default_factory=list)
    prompt: str = ""
    output_file: str = ""
    max_attempts: int = 1
    backoff_seconds: int = 0
    timeout_seconds: int = 600
    #: Agent loop budget for this node (tool iterations), not the retry count.
    max_iterations: int = 8
    #: The exact deliverable file(s) this node must produce, verified strictly
    #: after the turn. A missing/empty/placeholder file fails the node; there is
    #: no "largest file" fallback and another agent's file is never accepted.
    expected_output_files: list[str] = field(default_factory=list)
    #: RC12.4: scheduling metadata - higher priority dispatches first among ready nodes.
    priority: int = 0
    #: RC12.4: optional human/agent owner of the node.
    assignee: str = ""
    #: RC12.4: when true the node waits for a real ``approved`` decision before dispatch.
    requires_approval: bool = False
    #: RC12.4: approval state, empty when the node does not require approval.
    approval_state: str = ""
    #: RC12.4: artifact references produced by the node (output paths + metadata).
    outputs: list[str] = field(default_factory=list)
    #: RC12.4: optional path to the node's real log file.
    log_path: str = ""


class DagScheduler:
    """Validates, persists and runs a DAG of specialized agent nodes."""

    def __init__(self, store: Any, agent_runner: Any, registry: Any = None) -> None:
        self.store = store
        self.agent = agent_runner
        # RC11.2: when a unified AgentRuntime is supplied it becomes the single
        # production execution entry point for DAG nodes. The concrete AgentRunner
        # stays as the execution engine underneath it.
        self.runtime: Any = None
        self.registry = registry or get_registry()
        self._runs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def bind_runtime(self, runtime: Any) -> None:
        """Route DAG node execution through the unified AgentRuntime contract."""
        self.runtime = runtime

    # ------------------------------------------------------------------ public
    def start_run(
        self,
        project_id: str,
        goal: str,
        nodes: list[DagNode],
        *,
        kind: str = "research",
    ) -> dict[str, Any]:
        self.validate(nodes)
        coord = self.store.add_task(project_id, "DAG orchestration: " + goal[:60], kind="dag")
        coord_task_id = coord["task_id"]
        dag = self.store.add_dag_run(project_id, kind, "running", goal, coord_task_id=coord_task_id)
        dag_id = dag["dag_id"]
        for node in nodes:
            self.store.upsert_dag_node(dag_id, self._node_to_store(node))
        project_root = self._project_root(project_id)
        nodes_state: dict[str, dict[str, Any]] = {}
        for node in nodes:
            expected = self._node_expected_outputs(node)
            if not node.expected_output_files:
                node.expected_output_files = expected
            work_dir = self._node_work_dir(project_root, node)
            nodes_state[node.node_id] = {
                **node.__dict__,
                "state": PENDING,
                "attempts": 0,
                "task_id": None,
                "run_id": None,
                "error": None,
                "error_type": None,
                "error_classification": None,
                "error_traceback": None,
                "dispatched_at": None,
                "started_at": None,
                "finished_at": None,
                "expected_output_files": expected,
                "work_dir": str(work_dir),
                "priority": int(node.priority),
                "assignee": node.assignee or "",
                "requires_approval": bool(node.requires_approval),
                "approval_state": node.approval_state or "",
                "outputs": list(node.outputs or []),
                "log_path": node.log_path or "",
            }
        rt = {
            "dag_id": dag_id,
            "project_id": project_id,
            "project_root": project_root,
            "coord_task_id": coord_task_id,
            "goal": goal,
            # Reentrant: the loop holds it while marking a dependency failure, and
            # helpers called from inside that block take it again.
            "lock": threading.RLock(),
            "cancel": False,
            "nodes": nodes_state,
            "_worker_gen": {},
            "dag_state": "running",
            "finishing": False,
        }
        with self._lock:
            self._runs[dag_id] = rt
        self._emit(coord_task_id, dag_id, "dag.started", {"goal": goal, "nodeCount": len(nodes)})
        thread = threading.Thread(target=self._loop, args=(rt,), name="dag-" + dag_id, daemon=True)
        rt["thread"] = thread
        thread.start()
        return {
            "dagId": dag_id,
            "projectId": project_id,
            "coordinatorTaskId": coord_task_id,
            "state": "running",
            "nodes": [self._node_summary(n) for n in nodes],
        }

    def validate(self, nodes: list[DagNode]) -> None:
        ids = [n.node_id for n in nodes]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate node ids in the DAG")
        id_set = set(ids)
        for node in nodes:
            self.registry.require(node.agent)
            for dep in node.depends_on:
                if dep not in ids:
                    raise ValueError("node " + node.node_id + " depends on unknown node " + dep)
        state: dict[str, int] = {}
        adj = {n.node_id: n.depends_on for n in nodes}

        def dfs(u: str) -> None:
            state[u] = 1
            for v in adj.get(u, []):
                if state.get(v, 0) == 1:
                    raise ValueError("cycle detected in DAG: " + u + " -> " + v)
                if state.get(v, 0) == 0:
                    dfs(v)
            state[u] = 2

        for node in nodes:
            if state.get(node.node_id, 0) == 0:
                dfs(node.node_id)

    def cancel(self, dag_id: str) -> dict[str, Any]:
        with self._lock:
            rt = self._runs.get(dag_id)
        if rt is None:
            return {"dagId": dag_id, "cancelled": False, "reason": "unknown or already finished dag"}
        rt["cancel"] = True
        return {"dagId": dag_id, "cancelled": True, "state": "cancelling"}

    def pause(self, dag_id: str) -> dict[str, Any]:
        """RC12.4: human pause. The flag is persisted, so it survives a restart."""
        with self._lock:
            rt = self._runs.get(dag_id)
        if rt is None:
            return {"dagId": dag_id, "paused": False, "reason": "unknown or already finished dag"}
        run = self.store.set_dag_run_paused(dag_id, True)
        rt["paused"] = True
        return {"dagId": dag_id, "paused": True, "state": run["state"]}

    def resume(self, dag_id: str) -> dict[str, Any]:
        """RC12.4: human resume. Refuses to resume a terminal run."""
        with self._lock:
            rt = self._runs.get(dag_id)
        if rt is None:
            return {"dagId": dag_id, "resumed": False, "reason": "unknown or already finished dag"}
        run = self.store.set_dag_run_paused(dag_id, False)
        rt["paused"] = False
        return {"dagId": dag_id, "resumed": True, "state": run["state"]}

    def shutdown(self, timeout: float = 10.0) -> None:
        """Stop every live DAG and join its thread.

        The scheduler owns daemon threads that write to the store. Closing the
        store while one is mid-statement tears a live SQLite connection out from
        under that thread, which crashes the interpreter rather than raising. A
        caller that is done with the scheduler (a test teardown, a sidecar
        shutdown) must join the threads first.
        """
        with self._lock:
            runs = list(self._runs.values())
        for rt in runs:
            rt["cancel"] = True
        for rt in runs:
            thread = rt.get("thread")
            if thread is not None and thread.is_alive():
                thread.join(timeout=timeout)

    def approve_node(self, dag_id: str, node_id: str, decision: str, *, decided_by: str = "user") -> dict[str, Any]:
        """RC12.4: record a real approval decision on a gated node.

        ``decision`` must be ``approved`` or ``rejected``. Only a real approved
        decision lets the node dispatch; rejected keeps the node blocked.
        """
        if decision not in {"approved", "rejected"}:
            raise ValueError(f"unknown approval decision: {decision}")
        with self._lock:
            rt = self._runs.get(dag_id)
        if rt is None or node_id not in rt["nodes"]:
            raise KeyError(f"unknown dag node {node_id} in {dag_id}")
        node = self.store.set_dag_node_approval(dag_id, node_id, decision)
        rt["nodes"][node_id]["approval_state"] = decision
        self._emit(rt["coord_task_id"], dag_id, "task.approval_decided",
                   {"nodeId": node_id, "decision": decision, "decidedBy": decided_by})
        return node

    def get_run(self, dag_id: str) -> dict[str, Any] | None:
        dag = self.store.get_dag_run(dag_id)
        if dag is None:
            return None
        return {"dag": dag, "nodes": self.store.list_dag_nodes(dag_id)}

    def list_runs(self, project_id: str | None = None) -> list[dict[str, Any]]:
        runs = self.store.list_dag_runs(project_id)
        for run in runs:
            run["nodes"] = self.store.list_dag_nodes(run["dag_id"])
        return runs

    def reconcile_orphaned_runs(self) -> list[str]:
        """Mark DAGs left 'running' by a previous process as interrupted.

        The scheduler loop lives in in-process threads, so any run still marked
        ``running`` after a fresh sidecar start has no live scheduler to finish it.
        Persist the honest state via the store and emit ``dag.interrupted`` on the
        run's coordinator task so the event stream reflects reality.
        """
        affected = self.store.recover_dags()
        for dag_id in affected:
            try:
                dag = self.store.get_dag_run(dag_id)
            except Exception:  # noqa: BLE001 - reconciliation must not mask startup
                _log.debug("suppressed exception at %s:%d: %s", __name__, 293, sys.exc_info()[1])
                continue
            coord = (dag or {}).get("coord_task_id")
            if coord:
                self._emit(coord, dag_id, "dag.interrupted", {"reason": "scheduler process restarted"})
        return affected

    # ------------------------------------------------------------------ helpers
    def _node_to_store(self, node: DagNode) -> dict[str, Any]:
        return {
            "node_id": node.node_id,
            "task_id": None,
            "run_id": None,
            "agent": node.agent,
            "title": node.title,
            "depends_on": node.depends_on,
            "prompt": node.prompt,
            "state": PENDING,
            "attempts": 0,
            "error": None,
            "dispatched_at": None,
            "started_at": None,
            "finished_at": None,
            "output_file": node.output_file or None,
            "expected_output_files": list(node.expected_output_files or []),
            "priority": int(node.priority),
            "assignee": node.assignee or "",
            "requires_approval": 1 if node.requires_approval else 0,
            "approval_state": node.approval_state or "",
            "outputs": list(node.outputs or []),
            "log_path": node.log_path or "",
        }

    def _node_summary(self, node: DagNode) -> dict[str, Any]:
        return {
            "nodeId": node.node_id,
            "title": node.title,
            "agent": node.agent,
            "dependsOn": node.depends_on,
            "state": PENDING,
            "expectedOutputs": list(node.expected_output_files or []),
            "priority": int(node.priority),
            "assignee": node.assignee,
            "requiresApproval": bool(node.requires_approval),
            "approvalState": node.approval_state,
            "outputs": list(node.outputs or []),
            "logPath": node.log_path,
        }

    def _emit(self, coord_task_id: str, dag_id: str, type_: str, payload: dict[str, Any]) -> None:
        try:
            self.store.append_events(
                [
                    {
                        "task_id": coord_task_id,
                        "run_id": None,
                        "type": type_,
                        "payload": dict(payload, dagId=dag_id),
                    }
                ]
            )
        except Exception:  # noqa: BLE001 - telemetry must never crash the scheduler
            _log.debug("suppressed exception at %s:%d: %s", __name__, 354, sys.exc_info()[1])
            pass

    def _persist_node(self, rt: dict[str, Any], nid: str) -> None:
        node = rt["nodes"][nid]
        self.store.upsert_dag_node(
            rt["dag_id"],
            {
                "node_id": nid,
                "task_id": node.get("task_id"),
                "run_id": node.get("run_id"),
                "agent": node["agent"],
                "title": node["title"],
                "depends_on": node["depends_on"],
                "prompt": node["prompt"],
                "state": node["state"],
                "attempts": node.get("attempts", 0),
                "error": node.get("error"),
                "dispatched_at": node.get("dispatched_at"),
                "started_at": node.get("started_at"),
                "finished_at": node.get("finished_at"),
                "output_file": node.get("output_file"),
                "expected_output_files": list(node.get("expected_output_files") or []),
                "output_sha256": node.get("output_sha256"),
                "output_bytes": node.get("output_bytes"),
                "work_dir": node.get("work_dir"),
                "error_type": node.get("error_type"),
                "error_classification": node.get("error_classification"),
                "error_traceback": node.get("error_traceback"),
                "priority": int(node.get("priority") or 0),
                "assignee": node.get("assignee") or "",
                "requires_approval": 1 if node.get("requires_approval") else 0,
                "approval_state": node.get("approval_state") or "",
                "outputs": list(node.get("outputs") or []),
                "log_path": node.get("log_path") or "",
            },
        )

    def _project_root(self, project_id: str) -> Path:
        """Absolute project root for a node's isolated workspace."""
        project = self.store.get_project(project_id)
        return Path(project["root"]).expanduser().resolve()

    @staticmethod
    def _node_expected_outputs(node: DagNode) -> list[str]:
        """The exact deliverable file names a node must produce.

        Source order: an explicit ``node.expected_output_files`` wins; otherwise
        the agent's canonical ``default_outputs``. The node prompt is only a
        last-resort hint, and never a substitute for a declared artifact.
        """
        explicit = [str(name).strip() for name in (node.expected_output_files or []) if str(name).strip()]
        if explicit:
            return explicit
        try:
            agent_def = get_registry().get(node.agent)
        except Exception:  # noqa: BLE001 - a bad registry must not block dispatch
            _log.debug("suppressed exception at %s:%d: %s", __name__, 410, sys.exc_info()[1])
            agent_def = None
        canonical = [str(name).strip() for name in (agent_def.default_outputs if agent_def else []) if str(name).strip()]
        if canonical:
            return canonical
        # Fall back to a filename that literally appears in the prompt, if any.
        import re

        prompt = node.prompt or ""
        found: list[str] = []
        for token in re.findall(r"[\w./-]+\.(?:md|txt|csv|json|py|docx)", prompt):
            base = token.rsplit("/", 1)[-1]
            if base and base not in found:
                found.append(base)
        return found

    @staticmethod
    def _node_work_dir(project_root: Path, node: DagNode) -> Path:
        """One private writable tree per DAG node, so parallel agents cannot clobber each other."""
        return workspace_policy.agent_root(project_root, node.agent) / workspace_policy.slug(node.node_id)

    def _record_failure(
        self,
        rt: dict[str, Any],
        nid: str,
        error: str,
        *,
        error_type: str = "AgentError",
        error_classification: str = "error",
        traceback_text: str = "",
    ) -> None:
        """Mark a node failed with the full failure detail and persist + emit."""
        node = rt["nodes"][nid]
        with rt["lock"]:
            node["state"] = FAILED
            node["error"] = error
            node["error_type"] = error_type
            node["error_classification"] = error_classification
            node["error_traceback"] = traceback_text
            node["finished_at"] = _now()
            self._persist_node(rt, nid)
        self._emit(
            rt["coord_task_id"],
            rt["dag_id"],
            "agent.failed",
            {
                "nodeId": nid,
                "agent": node["agent"],
                "error": error,
                "errorType": error_type,
                "errorClassification": error_classification,
            },
        )
        self._emit(
            rt["coord_task_id"],
            rt["dag_id"],
            "dag.node.failed",
            {"nodeId": nid, "agent": node["agent"], "error": error, "errorType": error_type},
        )

    def _detect_output_file(self, rt: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
        """Strictly verify a node's declared deliverables.

        For each expected file, resolve it against the node's private work
        directory. There is no "largest file" fallback: a missing, empty or
        placeholder-only file fails the node. When more than one candidate for
        a name exists the check is ambiguous and fails rather than guessing.
        Only a file inside this node's own work dir is accepted, so another
        agent's output can never be claimed.

        Returns ``{"ok", "output_file", "outputs", "error", "error_type"}``.
        """
        work_dir = Path(node.get("work_dir") or "")
        project_root = rt.get("project_root")
        expected = [str(name) for name in (node.get("expected_output_files") or []) if str(name).strip()]
        outputs: list[dict[str, Any]] = []
        failures: list[str] = []
        primary = ""
        if not work_dir or not work_dir.is_dir():
            return {
                "ok": False,
                "output_file": "",
                "outputs": [],
                "error": "OutputMissing: node work directory not found",
                "error_type": "OutputMissing",
            }
        for name in expected:
            try:
                exact = workspace_policy.safe_child(work_dir, name)
            except ValueError as error:
                failures.append(f"{name}: {error}")
                outputs.append({"name": name, "ok": False, "reason": str(error)})
                continue
            candidate = exact
            if not candidate.is_file():
                base = Path(name).name
                matches: list[Path] = []
                for path in work_dir.rglob(base):
                    rel_parts = path.relative_to(work_dir).parts
                    if any(part in workspace_policy.IGNORED_PARTS for part in rel_parts):
                        continue
                    if path.is_file():
                        matches.append(path)
                if len(matches) == 1:
                    candidate = matches[0]
                elif len(matches) > 1:
                    failures.append(f"{name}: {len(matches)} candidate files in the node work dir; refusing to guess")
                    outputs.append({"name": name, "ok": False, "reason": "ambiguous matches"})
                    continue
            if not candidate.is_file():
                failures.append(f"{name}: file not found in {work_dir}")
                outputs.append({"name": name, "ok": False, "reason": "file not found", "work_dir": str(work_dir)})
                continue
            checked = workspace_policy.verify_deliverable(candidate)
            checked["name"] = name
            if project_root:
                checked["rel"] = workspace_policy.rel_posix(candidate, Path(project_root))
            outputs.append(checked)
            if not checked["ok"]:
                failures.append(f"{name}: {checked['reason']}")
                continue
            if not primary:
                primary = checked.get("rel") or str(candidate)
        if failures:
            missing = any("not found" in item for item in failures)
            error_type = "OutputMissing" if missing else "OutputInvalid"
            return {
                "ok": False,
                "output_file": "",
                "outputs": outputs,
                "error": error_type + ": " + "; ".join(failures),
                "error_type": error_type,
            }
        return {"ok": True, "output_file": primary, "outputs": outputs, "error": "", "error_type": ""}

    def _emit_artifact_events(self, rt: dict[str, Any], nid: str, verification: dict[str, Any], *, success: bool) -> None:
        """Surface per-deliverable outcomes as explicit artifact events."""
        coord = rt["coord_task_id"]
        dag_id = rt["dag_id"]
        for item in verification.get("outputs") or []:
            name = str(item.get("name") or "")
            if success and item.get("ok"):
                self._emit(
                    coord,
                    dag_id,
                    "artifact.registered",
                    {
                        "nodeId": nid,
                        "name": name,
                        "rel": item.get("rel"),
                        "sha256": item.get("sha256"),
                        "bytes": item.get("bytes"),
                    },
                )
            else:
                kind = "artifact.missing" if item.get("reason") == "file not found" else "artifact.rejected"
                self._emit(
                    coord,
                    dag_id,
                    kind,
                    {
                        "nodeId": nid,
                        "name": name,
                        "reason": item.get("reason"),
                        "workspace": item.get("work_dir") or rt["nodes"][nid].get("work_dir"),
                    },
                )

    def _compose_prompt(self, rt: dict[str, Any], node: dict[str, Any]) -> str:
        base = node["prompt"]
        completed = [
            rt["nodes"].get(d, {})
            for d in node["depends_on"]
            if rt["nodes"].get(d, {}).get("state") == COMPLETED
        ]
        if completed:
            lines = ["", "Upstream agents have completed. Read their output files as context:"]
            for dep in completed:
                out = dep.get("output_file") or ""
                line = "- " + dep["title"] + " (" + dep["agent"] + ")"
                if out:
                    line += ": " + out
                lines.append(line)
            base = base + "\n".join(lines)
        expected = [str(name) for name in (node.get("expected_output_files") or []) if str(name).strip()]
        if expected:
            work_dir = node.get("work_dir") or ""
            target_lines = ["", "Deliverable: you must produce the following file(s) inside your workspace:"]
            for name in expected:
                abs_path = str(Path(work_dir) / name) if work_dir else name
                target_lines.append(f"- {name}  (write it exactly here: {abs_path})")
            target_lines.append(
                "Write the content directly to these exact paths. Do not write the same "
                "filename in another directory and do not write outside this workspace."
            )
            base = base + "\n".join(target_lines)
        return base

    def _dispatch_node(self, rt: dict[str, Any], nid: str) -> dict[str, Any]:
        """Start one real agent turn for a node, isolated to its work dir.

        Routes through the unified :class:`AgentRuntime` contract when one is
        bound; otherwise it keeps the direct ``AgentRunner`` path so existing
        embeddings stay compatible. Raises on a dispatch failure so the caller can
        record a genuine ``agent.failed`` / ``dag.node.failed``.
        """
        node = rt["nodes"][nid]
        work_dir = Path(node.get("work_dir") or "")
        if work_dir:
            work_dir.mkdir(parents=True, exist_ok=True)
        prompt = self._compose_prompt(rt, node)
        common: dict[str, Any] = {
            "project_id": rt["project_id"],
            "title": "[DAG:" + nid + "] " + node["title"],
            "prompt": prompt,
            "approval_mode": "auto",
            "max_iterations": int(node.get("max_iterations") or 8),
            "timeout_seconds": node["timeout_seconds"],
            "expected_output_files": list(node.get("expected_output_files") or []),
            "workspace_dir": work_dir or None,
            "enforce_write_scope": True,
            "dag_id": rt["dag_id"],
            "agent_name": str(node.get("agent") or ""),
        }
        runtime = self.runtime
        if runtime is not None and hasattr(runtime, "start"):
            context = ExecutionContext(
                project_id=common["project_id"],
                title=common["title"],
                prompt=common["prompt"],
                runtime_type=getattr(runtime, "runtime_type", "agent-runtime"),
                workspace=str(work_dir) if work_dir else "",
                project_root=str(rt.get("project_root") or ""),
                approval_mode=common["approval_mode"],
                max_iterations=common["max_iterations"],
                timeout_seconds=common["timeout_seconds"],
                expected_output_files=common["expected_output_files"],
                enforce_write_scope=common["enforce_write_scope"],
                dag_id=common["dag_id"],
                agent_name=common["agent_name"],
            )
            handle = runtime.start(context)
            task_id = str(handle.task_id)
            run_id = str(handle.run_id)
            if not task_id or not run_id:
                raise RuntimeError(f"runtime {type(runtime).__name__} returned no task/run id")
            return {
                "taskId": task_id,
                "runId": run_id,
                "state": "running",
                "runtimeType": getattr(handle, "runtime_type", ""),
                "runtimeSessionId": getattr(handle, "runtime_session_id", ""),
            }
        return self.agent.start(**common)

    def _cancel_node_run(self, run_id: str, reason: str = "dag cancelled") -> None:
        """Stop a node run through the runtime when one is bound."""
        runtime = self.runtime
        if runtime is not None and hasattr(runtime, "cancel"):
            runtime.cancel(run_id, reason=reason)
            return
        self.agent.cancel(run_id, reason)

    # ------------------------------------------------------------------ loop
    def _loop(self, rt: dict[str, Any]) -> None:
        lock = rt["lock"]
        dag_id = rt["dag_id"]
        coord = rt["coord_task_id"]
        try:
            while True:
                if rt["cancel"]:
                    self._cancel_all(rt)
                    break
                # RC12.4 human pause: while a non-terminal run is paused, nothing is
                # dispatched and the loop just waits. The pause flag lives in the
                # store so it survives a scheduler restart. A store hiccup here must
                # not kill the scheduling loop; treat it as "not paused".
                try:
                    paused = bool(self.store.get_dag_run(dag_id).get("paused"))
                except Exception:  # noqa: BLE001 - store failures are non-fatal here
                    _log.debug("suppressed exception at %s:%d: %s", __name__, 689, sys.exc_info()[1])
                    paused = False
                if paused:
                    time.sleep(0.3)
                    continue
                with lock:
                    ready = [n for n in rt["nodes"].values() if n["state"] not in TERMINAL_STATES and n["state"] != RUNNING]
                    # Higher-priority ready nodes are dispatched first.
                    ready.sort(key=lambda n: -int(n.get("priority") or 0))
                    for node in ready:
                        nid = node["node_id"]
                        if node["state"] in TERMINAL_STATES or node["state"] == RUNNING:
                            continue
                        deps_ok = all(
                            rt["nodes"].get(d, {}).get("state") == COMPLETED
                            for d in node["depends_on"]
                        )
                        if not deps_ok:
                            if node["state"] == PENDING:
                                node["state"] = WAITING_DEPENDENCY
                                self._persist_node(rt, nid)
                                self._emit(coord, dag_id, "task.waiting_dependency", {"nodeId": nid})
                            continue
                        # RC12.4 approval gate: a node that requires approval must have
                        # a real "approved" decision before it is dispatched. A
                        # pending/empty/rejected approval never runs the node.
                        if node.get("requires_approval") and node.get("approval_state") != "approved":
                            if not node.get("approval_state"):
                                node["approval_state"] = "pending"
                                self._persist_node(rt, nid)
                                self._emit(coord, dag_id, "task.approval_requested", {"nodeId": nid})
                            continue
                        node["state"] = RUNNING
                        node["dispatched_at"] = _now()
                        self._persist_node(rt, nid)
                        self._emit(coord, dag_id, "agent.dispatched", {"nodeId": nid, "agent": node["agent"], "title": node["title"]})
                        self._emit(coord, dag_id, "task.ready", {"nodeId": nid, "agent": node["agent"]})
                        worker = threading.Thread(
                            target=self._node_worker, args=(rt, nid), name="dag-node-" + nid, daemon=True
                        )
                        node["_thread"] = worker
                        node.setdefault("_worker_generation", 0)
                        node["_worker_generation"] += 1
                        rt["_worker_gen"][nid] = node["_worker_generation"]
                        worker.start()
                    # mark nodes waiting on a failed dependency as failed
                    for nid, node in rt["nodes"].items():
                        if node["state"] != WAITING_DEPENDENCY:
                            continue
                        failed_deps = [
                            d for d in node["depends_on"] if rt["nodes"].get(d, {}).get("state") == FAILED
                        ]
                        if failed_deps:
                            self._record_failure(
                                rt,
                                nid,
                                "dependency failed: " + ", ".join(failed_deps),
                                error_type="DependencyFailed",
                                error_classification="dependency",
                            )
                    all_terminal = all(n["state"] in TERMINAL_STATES for n in rt["nodes"].values())
                if all_terminal:
                    # Finish outside the lock so worker threads can still drain.
                    self._finish(rt)
                    break
                time.sleep(0.3)
        except Exception as error:  # noqa: BLE001 - the scheduler must never die silently
            _log.debug("suppressed exception at %s:%d: %s", __name__, 755, sys.exc_info()[1])
            rt["dag_state"] = "failed"
            try:
                self.store.set_dag_run_state(dag_id, "failed")
            except Exception:  # noqa: BLE001 - the run may already be terminal
                _log.debug("suppressed exception at %s:%d: %s", __name__, 759, sys.exc_info()[1])
                pass
            self._emit(coord, dag_id, "dag.failed", {"error": type(error).__name__ + ": " + str(error)})
            traceback.print_exc()

    def _node_worker(self, rt: dict[str, Any], nid: str) -> None:
        lock = rt["lock"]
        node = rt["nodes"][nid]
        dag_id = rt["dag_id"]
        coord = rt["coord_task_id"]
        max_attempts = max(1, int(node["max_attempts"]))
        backoff = max(0, int(node["backoff_seconds"]))
        while True:
            # A stale worker (superseded by a retry dispatch) or a DAG that has
            # already reached a terminal state must not touch node state.
            with lock:
                stale = node.get("_worker_generation") != rt["_worker_gen"].get(nid)
                dag_terminal = rt["dag_state"] in TERMINAL_DAG_STATES or rt.get("finishing")
            if stale or dag_terminal:
                return
            try:
                # Count this dispatch as an attempt, so ``attempts`` is the number
                # of times the node has been run (the retry-budget basis).
                with lock:
                    rt["nodes"][nid]["attempts"] = rt["nodes"][nid].get("attempts", 0) + 1
                    self._persist_node(rt, nid)
                started = self._dispatch_node(rt, nid)
                with lock:
                    node["task_id"] = started["taskId"]
                    node["run_id"] = started["runId"]
                    node["started_at"] = _now()
                    self._persist_node(rt, nid)
                self._emit(
                    coord,
                    dag_id,
                    "agent.started",
                    {
                        "nodeId": nid,
                        "agent": node["agent"],
                        "taskId": started["taskId"],
                        "runId": started["runId"],
                        "workDir": node.get("work_dir"),
                    },
                )
                task_id = started["taskId"]
                run_id = started["runId"]
                deadline = time.monotonic() + max(30, int(node["timeout_seconds"]))
                while True:
                    if rt["cancel"]:
                        try:
                            self._cancel_node_run(run_id)
                        except Exception:  # noqa: BLE001  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
                            _log.debug("suppressed exception at %s:%d: %s", __name__, 810, sys.exc_info()[1])
                            pass
                        with lock:
                            node["state"] = CANCELLED
                            node["finished_at"] = _now()
                            self._persist_node(rt, nid)
                        self._emit(coord, dag_id, "agent.failed", {"nodeId": nid, "agent": node["agent"], "error": "cancelled"})
                        return
                    try:
                        task = self.store.get_task(task_id)
                    except Exception:  # noqa: BLE001  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
                        _log.debug("suppressed exception at %s:%d: %s", __name__, 820, sys.exc_info()[1])
                        task = {}
                    st = task.get("state")
                    if st is None:
                        # The task row vanished (cleanup, store fault). Never poll
                        # forever: fail the attempt after a bounded grace window so
                        # the worker thread always terminates.
                        if time.monotonic() > deadline:
                            self._record_failure(
                                rt,
                                nid,
                                "task row disappeared while the node was running",
                                error_type="TaskVanished",
                                error_classification="store",
                            )
                            return
                        time.sleep(0.5)
                        continue
                    if st == "completed":
                        verification = self._detect_output_file(rt, node)
                        with lock:
                            rt["nodes"][nid]["verification"] = verification
                            rt["nodes"][nid]["finished_at"] = _now()
                        if not verification["ok"]:
                            detail = self._task_failure_detail(task_id) or {}
                            err = verification.get("error") or "deliverable verification failed"
                            self._emit_artifact_events(rt, nid, verification, success=False)
                            with lock:
                                attempts = rt["nodes"][nid]["attempts"]
                                self._persist_node(rt, nid)
                            if attempts < max_attempts:
                                self._emit(
                                    coord,
                                    dag_id,
                                    "task.retrying",
                                    {
                                        "nodeId": nid,
                                        "attempt": attempts,
                                        "error": err,
                                        "errorType": verification.get("error_type"),
                                    },
                                )
                                if backoff:
                                    time.sleep(backoff)
                                # Retry: hand the node back to the scheduler loop for a
                                # fresh attempt rather than re-dispatching inline.
                                with lock:
                                    rt["nodes"][nid]["state"] = READY
                                    self._persist_node(rt, nid)
                                return
                            self._record_failure(
                                rt,
                                nid,
                                err,
                                error_type=str(verification.get("error_type") or "OutputInvalid"),
                                error_classification=str(detail.get("classification") or "output_invalid"),
                                traceback_text=str(detail.get("traceback") or ""),
                            )
                            return
                        with lock:
                            rt["nodes"][nid]["state"] = COMPLETED
                            rt["nodes"][nid]["output_file"] = verification["output_file"]
                            out_meta = verification["outputs"][0] if verification.get("outputs") else {}
                            rt["nodes"][nid]["output_sha256"] = out_meta.get("sha256")
                            rt["nodes"][nid]["output_bytes"] = out_meta.get("bytes")
                            self._persist_node(rt, nid)
                        self._emit_artifact_events(rt, nid, verification, success=True)
                        self._emit(
                            coord,
                            dag_id,
                            "agent.completed",
                            {
                                "nodeId": nid,
                                "agent": node["agent"],
                                "taskId": task_id,
                                "outputFile": verification["output_file"],
                            },
                        )
                        self._emit(coord, dag_id, "dag.node.completed", {"nodeId": nid})
                        return
                    if st in ("failed", "failed_cancellation"):
                        detail = self._task_failure_detail(task_id) or {}
                        err = detail.get("error") or task.get("error") or "task failed"
                        with lock:
                            attempts = rt["nodes"][nid]["attempts"]
                        if attempts < node["max_attempts"]:
                            self._emit(
                                coord,
                                dag_id,
                                "task.retrying",
                                {
                                    "nodeId": nid,
                                    "attempt": attempts,
                                    "error": err,
                                    "errorType": detail.get("errorType"),
                                },
                            )
                            if backoff:
                                time.sleep(backoff)
                            # Retry: hand the node back to the scheduler loop for a
                            # fresh attempt rather than re-dispatching inline.
                            with lock:
                                rt["nodes"][nid]["state"] = READY
                                self._persist_node(rt, nid)
                            return
                        self._record_failure(
                            rt,
                            nid,
                            err,
                            error_type=str(detail.get("errorType") or "AgentError"),
                            error_classification=str(detail.get("classification") or "error"),
                            traceback_text=str(detail.get("traceback") or ""),
                        )
                        return
                    if st == "cancelled":
                        with lock:
                            rt["nodes"][nid]["state"] = CANCELLED
                            rt["nodes"][nid]["finished_at"] = _now()
                            self._persist_node(rt, nid)
                        self._emit(coord, dag_id, "agent.failed", {"nodeId": nid, "agent": node["agent"], "error": "cancelled"})
                        return
                    if st == "interrupted":
                        with lock:
                            rt["nodes"][nid]["state"] = INTERRUPTED
                            rt["nodes"][nid]["finished_at"] = _now()
                            self._persist_node(rt, nid)
                        self._emit(coord, dag_id, "agent.failed", {"nodeId": nid, "agent": node["agent"], "error": "interrupted"})
                        return
                    time.sleep(0.5)
            except Exception as error:  # noqa: BLE001 - dispatch/start failure
                _log.debug("suppressed exception at %s:%d: %s", __name__, 949, sys.exc_info()[1])
                self._record_failure(
                    rt,
                    nid,
                    "dispatch failed: " + type(error).__name__ + ": " + str(error),
                    error_type=type(error).__name__,
                    error_classification="exception",
                    traceback_text=traceback.format_exc()[-4000:],
                )
                return

    def _task_failure_detail(self, task_id: str) -> dict[str, Any]:
        """The latest ``task.failed`` event payload for a task (error type/traceback)."""
        try:
            events = self.store.events_page(task_id, since_seq=0, limit=500)
        except Exception:  # noqa: BLE001  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
            _log.debug("suppressed exception at %s:%d: %s", __name__, 964, sys.exc_info()[1])
            return {}
        detail: dict[str, Any] = {}
        for ev in events:
            if ev.get("type") != "task.failed":
                continue
            payload = ev.get("payload") or {}
            detail = {
                "error": str(payload.get("error") or ""),
                "errorType": str(payload.get("errorType") or payload.get("error") or ""),
                "classification": str(payload.get("classification") or ""),
                "traceback": str(payload.get("traceback") or ""),
            }
        return detail

    def _cancel_all(self, rt: dict[str, Any]) -> None:
        lock = rt["lock"]
        with lock:
            for nid, node in rt["nodes"].items():
                if node["state"] == RUNNING and node.get("run_id"):
                    try:
                        self._cancel_node_run(node["run_id"])
                    except Exception:  # noqa: BLE001  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
                        _log.debug("suppressed exception at %s:%d: %s", __name__, 986, sys.exc_info()[1])
                        pass
                if node["state"] not in TERMINAL_STATES:
                    node["state"] = CANCELLED
                    node["finished_at"] = _now()
                    self._persist_node(rt, nid)
            rt["dag_state"] = "cancelled"
            self.store.set_dag_run_state(rt["dag_id"], "cancelled")
            self._emit(rt["coord_task_id"], rt["dag_id"], "dag.cancelled", self._summary(rt))

    def _finish(self, rt: dict[str, Any]) -> None:
        # Publish the finishing flag BEFORE draining/forcing, so a worker that is
        # still polling knows to stop writing node state the moment the safety
        # net takes over. Without it, a stuck worker could write COMPLETED
        # after the DAG was already declared finished, splitting store state
        # from the final summary.
        with rt["lock"]:
            rt["finishing"] = True
        # Let the worker threads drain before finalizing, so no node is still
        # writing its terminal state/events after the DAG is declared finished.
        for node in rt["nodes"].values():
            worker = node.get("_thread")
            if worker is not None and worker.is_alive():
                worker.join(timeout=5.0)
        summary = self._summary(rt)
        # Safety net: a node whose worker thread refused to drain (stuck run)
        # must not leave the DAG with a non-terminal node forever. Force it into
        # a terminal state so the run can honestly complete/fail.
        for node in rt["nodes"].values():
            if node.get("state") not in TERMINAL_STATES:
                node["state"] = INTERRUPTED
                node["finished_at"] = _now()
                self._persist_node(rt, node["node_id"])
        all_ok = all(n["state"] == COMPLETED for n in rt["nodes"].values())
        if all_ok:
            state = "completed"
        else:
            succeeded = any(n["state"] == COMPLETED for n in rt["nodes"].values())
            # Some nodes finished, some did not -> partial; a DAG with no
            # successful node at all is a hard failure. Either way it is not a
            # success, so ``dag.failed`` is emitted to the stream.
            state = "partial" if succeeded else "failed"
        with rt["lock"]:
            rt["dag_state"] = state
        try:
            self.store.set_dag_run_state(rt["dag_id"], state)
        except Exception:  # noqa: BLE001 - the run may already be terminal (e.g. cancelled)
            _log.debug("suppressed exception at %s:%d: %s", __name__, 1032, sys.exc_info()[1])
            pass
        if all_ok:
            self._emit(rt["coord_task_id"], rt["dag_id"], "dag.completed", {**summary, "state": state})
        else:
            self._emit(rt["coord_task_id"], rt["dag_id"], "dag.failed", {**summary, "state": state})
        with self._lock:
            self._runs.pop(rt["dag_id"], None)

    def _summary(self, rt: dict[str, Any]) -> dict[str, Any]:
        nodes = []
        for nid, node in rt["nodes"].items():
            nodes.append(
                {
                    "nodeId": nid,
                    "title": node["title"],
                    "agent": node["agent"],
                    "state": node["state"],
                    "taskId": node.get("task_id"),
                    "runId": node.get("run_id"),
                    "attempts": node.get("attempts", 0),
                    "error": node.get("error"),
                    "errorType": node.get("error_type"),
                    "outputFile": node.get("output_file"),
                    "expectedOutputFiles": list(node.get("expected_output_files") or []),
                    "workDir": node.get("work_dir"),
                }
            )
        return {"dagId": rt["dag_id"], "nodes": nodes, "nodeCount": len(nodes)}


class ResearchDirector:
    """Turns a research goal into a DAG and runs it through the scheduler."""

    def __init__(
        self,
        store: Any,
        agent_runner: Any,
        scheduler: DagScheduler,
        orchestrator: HarnessOrchestrator | None = None,
        registry: Any = None,
    ) -> None:
        self.store = store
        self.agent = agent_runner
        self.scheduler = scheduler
        self.orchestrator = orchestrator or HarnessOrchestrator()
        self.registry = registry or get_registry()

    def plan_dag(self, goal: str) -> tuple[Any, list[DagNode]]:
        plan = self.orchestrator.plan(goal)
        nodes: list[DagNode] = []
        for item in plan.tasks:
            agent_def = self.registry.get(item.agent) or self.registry.get("research-planner")
            retry = agent_def.retry_policy if agent_def else {"maxAttempts": 1, "backoffSeconds": 0}
            nodes.append(
                DagNode(
                    node_id=item.id,
                    title=item.title,
                    agent=item.agent,
                    depends_on=list(item.dependsOn),
                    prompt=item.description,
                    max_attempts=int(retry.get("maxAttempts", 1)),
                    backoff_seconds=int(retry.get("backoffSeconds", 0)),
                    timeout_seconds=agent_def.timeout_seconds if agent_def else 600,
                    expected_output_files=[str(name) for name in (item.outputs or []) if str(name).strip()],
                )
            )
        return plan, nodes

    def direct(self, project_id: str, goal: str, nodes: list[DagNode] | None = None) -> dict[str, Any]:
        plan = None
        if nodes is None:
            plan, nodes = self.plan_dag(goal)
        result = self.scheduler.start_run(project_id, goal, nodes)
        result["plan"] = plan.describe() if plan is not None else None
        return result
