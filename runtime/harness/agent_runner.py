"""Real OpenHands agent runs driven by the local harness.

The harness owns the task/run rows and the event log; the OpenHands adapter owns
the agent loop. This module is the seam: it gives the adapter a recorder that
writes straight into SQLite, so the desktop UI sees the same live stream it
already consumes for local command runs.
"""

from __future__ import annotations
import logging
import sys

import os
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Iterable

import psutil

from runtime.adapters.openhands.adapter import AdapterConfig, AgentTurnFailed, OpenHandsRuntimeAdapter
from runtime.harness.executor import kill_tree, pid_alive
from runtime.harness import workspace_policy
from runtime.llm_provider import ProviderError, resolve_provider

GRACE_SECONDS = 6.0

#: Once a task reaches one of these states it must never move again. The store
#: enforces the same rule; this set keeps the runner from even trying.
TERMINAL_TASK_STATES = frozenset(
    {"completed", "failed", "cancelled", "failed_cancellation", "interrupted"}
)



_log = logging.getLogger(__name__)
class AgentError(RuntimeError):
    """A live agent run cannot start or cannot continue."""


class StoreRecorder:
    """Recorder interface expected by :class:`OpenHandsRuntimeAdapter`."""

    def __init__(
        self,
        store: Any,
        task_id: str,
        run_id: str,
        *,
        closed: threading.Event | None = None,
    ) -> None:
        self.store = store
        self.task_id = task_id
        self.run_id = run_id
        self._lock = threading.Lock()
        #: Set once the owning runner is shutting down. A background thread can
        #: outlive the shutdown barrier; such a late write is dropped here instead
        #: of executing against a connection that the main thread has closed
        #: (RC11.7 thread-safety fix for the SQLite access violation).
        self._closed = closed

    @property
    def last_seq(self) -> int:
        return int(self.store.last_seq(self.task_id))

    def _append(self, rows: list[dict[str, Any]]) -> int:
        if not rows:
            return 0
        # Drop a late write from a lingering background thread rather than touching
        # a closed SQLite connection.
        if self._closed is not None and self._closed.is_set():
            return 0
        with self._lock:
            return int(self.store.append_events(rows))

    def record(
        self,
        rf_type: str,
        payload: dict[str, Any] | None = None,
        *,
        raw_event_type: str | None = None,
        raw_event_id: str | None = None,
    ) -> dict[str, Any]:
        row = {
            "task_id": self.task_id,
            "run_id": self.run_id,
            "type": rf_type,
            "payload": payload or {},
            "source": {
                "runtime": "openhands",
                "raw_event_type": raw_event_type,
                "raw_event_id": raw_event_id,
            },
        }
        self._append([row])
        return row

    def record_many(self, mapped: Iterable[Any]) -> int:
        rows = []
        for item in mapped:
            rows.append(
                {
                    "task_id": getattr(item, "task_id", self.task_id) or self.task_id,
                    "run_id": self.run_id,
                    "type": getattr(item, "type", "runtime.log"),
                    "payload": getattr(item, "payload", {}) or {},
                    "source": {
                        "runtime": getattr(item, "runtime", "openhands"),
                        "raw_event_type": getattr(item, "raw_event_type", None),
                        "raw_event_id": getattr(item, "raw_event_id", None),
                    },
                }
            )
        return self._append(rows)


class _LiveAgent:
    __slots__ = (
        "task_id",
        "run_id",
        "thread",
        "adapter",
        "recorder",
        "stop_requested",
        "baseline",
        "cancel_worker",
        "timed_out",
        "finished",
        "owned",
        "started_at",
        "failure",
        "project_id",
        "project_root",
        "workspace",
        "expected_outputs",
        "enforce_write_scope",
        "verification",
        "output_file",
        "before_snapshot",
    )

    def __init__(self, task_id: str, run_id: str, adapter: OpenHandsRuntimeAdapter, recorder: StoreRecorder) -> None:
        self.task_id = task_id
        self.run_id = run_id
        self.adapter = adapter
        self.recorder = recorder
        self.thread: threading.Thread | None = None
        self.stop_requested = False
        self.baseline: set[int] = set()
        self.cancel_worker: threading.Thread | None = None
        self.timed_out = False
        self.finished = False
        # Every descendant seen during this turn, so an orphan stays visible even
        # after its parent died and it left the process tree.
        self.owned: set[int] = set()
        self.started_at = time.time()
        self.failure: dict[str, Any] | None = None
        self.project_id = ""
        self.project_root = Path(".")
        self.workspace = Path(".")
        self.expected_outputs: list[str] = []
        self.enforce_write_scope = False
        self.verification: dict[str, Any] = {}
        self.output_file = ""
        self.before_snapshot: dict[str, tuple[int, int]] = {}


def _survivors(pids: Iterable[int]) -> list[int]:
    """Only the pids that are still alive, newest list first."""
    return [pid for pid in pids if pid_alive(pid)]


def _quietly(action: Callable[[], Any]) -> Callable[[], None]:
    """Wrap an SDK call so a background thread can never raise into the worker."""

    def run() -> None:
        try:
            action()
        except BaseException:  # noqa: BLE001 - a stop that fails still stops here
            pass

    return run


def _descendants() -> list[tuple[int, float]]:
    """(pid, create_time) for every live descendant of this sidecar process."""
    try:
        parent = psutil.Process(os.getpid())
        children = parent.children(recursive=True)
    except psutil.Error:
        return []
    found: list[tuple[int, float]] = []
    for child in children:
        try:
            if child.is_running():
                found.append((child.pid, child.create_time()))
        except psutil.Error:
            continue
    return found


def track_owned(live: "_LiveAgent") -> set[int]:
    """Remember descendants created during this turn (they are the run's children)."""
    for pid, created in _descendants():
        if created >= live.started_at - 1.0:
            live.owned.add(pid)
    return live.owned


def kill_owned(live: "_LiveAgent") -> list[int]:
    """Kill the run's processes youngest-first, then report what actually died.

    Youngest first matters: a PowerShell host starts before the python.exe it runs,
    so killing by discovery order would drop the parent and orphan the child before
    it is ever touched.
    """
    track_owned(live)
    created: dict[int, float] = {}
    for pid, when in _descendants():
        created[pid] = when
    targets = sorted(live.owned, key=lambda pid: created.get(pid, 0.0), reverse=True)
    for pid in targets:
        kill_tree(pid)
    return targets


def python_children() -> set[int]:
    """Python processes owned by this sidecar process (never the whole machine)."""
    try:
        parent = psutil.Process(os.getpid())
    except psutil.Error:
        return set()
    found: set[int] = set()
    for child in parent.children(recursive=True):
        try:
            if child.is_running() and child.name().lower().startswith("python"):
                found.add(child.pid)
        except psutil.Error:
            continue
    return found


class AgentRunner:
    """Starts, streams and stops real OpenHands agent turns."""

    def __init__(
        self,
        store: Any,
        *,
        provider_factory: Callable[[], Any] = resolve_provider,
        adapter_factory: Callable[..., OpenHandsRuntimeAdapter] = OpenHandsRuntimeAdapter,
        guard: Any = None,
        auditor: Any = None,
        resource_budget: Any = None,
    ) -> None:
        self.store = store
        self.provider_factory = provider_factory
        self.adapter_factory = adapter_factory
        # P0 cost protection. Injected by the sidecar; when absent the adapter
        # builds a plain LLM and behaviour is exactly as before.
        self.guard = guard
        self.auditor = auditor
        self.resource_budget = resource_budget
        self._live: dict[str, _LiveAgent] = {}
        self._lock = threading.Lock()
        #: Set on shutdown so background threads stop writing to the store before
        #: the main thread closes the SQLite connection (RC11.7 fix).
        self._closed = threading.Event()
        #: Background threads spawned for this runner, joined at shutdown.
        self._background: set[threading.Thread] = set()
        self._background_lock = threading.Lock()

    def _register_background(self, thread: threading.Thread) -> threading.Thread:
        """Track a background thread so ``shutdown()`` can wait for it to exit."""
        with self._background_lock:
            self._background.add(thread)
        return thread

    def profile(self) -> dict[str, Any]:
        """The saved agent profile, used whenever a caller omits a value."""
        from .agent_config import load_profile

        saved = load_profile(self.store)
        profile: dict[str, Any] = {"prompt": "", "model": "", "approvalMode": "auto", "maxIterations": 8}
        profile.update({key: saved[key] for key in ("prompt", "model", "approvalMode", "maxIterations") if key in saved})
        return profile

    def resolved(self, **overrides: Any) -> Any:
        """Resolve the saved profile plus request overrides; raises AgentError on a bad request."""
        from .agent_config import ConfigError, resolve_agent_config

        try:
            return resolve_agent_config(self.store, **overrides)
        except ConfigError as error:
            raise AgentError(str(error)) from error

    def start(
        self,
        project_id: str,
        title: str,
        prompt: str,
        *,
        approval_mode: str = "auto",
        max_iterations: int = 8,
        timeout_seconds: int = 900,
        expected_output_files: Iterable[str] | None = None,
        workspace_dir: str | Path | None = None,
        enforce_write_scope: bool = False,
        dag_id: str = "",
        agent_name: str = "",
        provider_override: dict | None = None,
    ) -> dict[str, Any]:
        saved = self.profile()
        if not str(prompt or "").strip():
            prompt = str(saved.get("prompt") or "")
        if not str(prompt or "").strip():
            raise AgentError("prompt must not be empty and the saved profile has no default prompt")
        model_override = str(saved.get("model") or "")
        if approval_mode not in ("auto", "always"):
            approval_mode = str(saved.get("approvalMode") or "auto")
        project = self.store.get_project(project_id)
        root = Path(project["root"])
        root.mkdir(parents=True, exist_ok=True)
        workspace = Path(workspace_dir) if workspace_dir else root
        if not workspace.is_absolute():
            workspace = root / workspace
        workspace = workspace.resolve()
        real_root = root.resolve()
        if workspace != real_root and real_root not in workspace.parents:
            raise AgentError("workspace_dir must stay inside the project root")
        workspace.mkdir(parents=True, exist_ok=True)
        expected = [str(item) for item in (expected_output_files or []) if str(item).strip()]
        for name in expected:
            try:
                workspace_policy.safe_child(workspace, name)
            except ValueError as error:
                raise AgentError(f"invalid expected output file {name!r}: {error}") from error
        try:
            from runtime.harness.request_provider import resolve_request_provider

            provider = resolve_request_provider(self.provider_factory, provider_override)
            api_key = provider.require_key()
        except ProviderError as error:
            raise AgentError(str(error)) from error

        task = self.store.add_task(project_id, title or "Agent task", kind="agent")
        attempt = self.store.next_attempt(task["task_id"])
        run = self.store.add_run(task["task_id"], attempt, prompt, str(root), state="queued")
        task_id, run_id = task["task_id"], run["run_id"]

        recorder = StoreRecorder(self.store, task_id, run_id, closed=self._closed)
        recorder.record(
            "task.created",
            {
                "goal": prompt,
                "workspace": str(workspace),
                "projectRoot": str(root),
                "expectedOutputFiles": expected,
                "kind": "agent",
            },
        )
        recorder.record("task.input", {"text": prompt, "sender": "operator"})
        self.store.set_task_state(task_id, "queued")

        config = AdapterConfig(
            workspace=workspace,
            model=(
                model_override
                if model_override and "/" in model_override
                else f"openai/{model_override or provider.model}"
            ),
            base_url=provider.base_url,
            api_key=api_key,
            max_iterations_per_run=max(int(max_iterations), 1),
            confirmation="always" if approval_mode == "always" else "never",
            state_dir=workspace / ".rf",
            persistence_dir=workspace / ".rf" / "conversation",
            guard=self.guard,
            auditor=self.auditor,
            resource_budget=self.resource_budget,
            provider=str(getattr(provider, "name", "") or ""),
            dag_id=dag_id,
            agent_name=agent_name,
        )
        adapter = self.adapter_factory(config, recorder, task_id)
        adapter.build()

        live = _LiveAgent(task_id, run_id, adapter, recorder)
        live.project_id = project_id
        live.project_root = root.resolve()
        live.workspace = workspace
        live.expected_outputs = expected
        live.enforce_write_scope = enforce_write_scope
        live.before_snapshot = workspace_policy.snapshot(root)
        live.baseline = python_children()
        with self._lock:
            self._live[run_id] = live

        recorder.record(
            "task.started",
            {
                "approval_mode": approval_mode,
                "timeout_seconds": timeout_seconds,
                "workspace": str(workspace),
                "expectedOutputFiles": expected,
                "writeScopeEnforced": enforce_write_scope,
            },
        )
        self.store.set_task_state(task_id, "running")
        self.store.update_run(run_id, state="running")

        thread = self._register_background(
            threading.Thread(
                target=self._run, args=(live, prompt, timeout_seconds), name=f"agent-{run_id}", daemon=True
            )
        )
        live.thread = thread
        thread.start()
        if timeout_seconds and float(timeout_seconds) > 0:
            watchdog = self._register_background(
                threading.Thread(
                    target=self._watchdog,
                    args=(live, float(timeout_seconds)),
                    name=f"agent-watchdog-{run_id}",
                    daemon=True,
                )
            )
            watchdog.start()
        return {
            "taskId": task_id,
            "runId": run_id,
            "state": "running",
            "approvalMode": approval_mode,
            "workspace": str(workspace),
            "expectedOutputFiles": expected,
        }

    def _watchdog(self, live: _LiveAgent, timeout_seconds: float) -> None:
        """Hard wall-clock limit for one agent turn (P1-13).

        The supervisor cannot rely on the model finishing on its own: a blocked
        terminal command can outlive every polite signal, so the watchdog kills
        the process tree and lets the normal failure path record a timeout.
        """
        deadline = time.time() + timeout_seconds
        while time.time() < deadline:
            time.sleep(0.25)
            track_owned(live)
            with self._lock:
                if self._live.get(live.run_id) is None:
                    return
        with self._lock:
            if self._live.get(live.run_id) is None:
                return
        live.timed_out = True
        live.recorder.record(
            "runtime.log",
            {
                "level": "warn",
                "message": f"agent turn exceeded {timeout_seconds:.0f}s; terminating the process tree",
            },
        )
        live.recorder.record(
            "runtime.log",
            {"level": "info", "message": f"terminating {len(kill_owned(live))} process(es) for this turn"},
        )
        hard_stop = getattr(live.adapter, "hard_stop", None)
        if callable(hard_stop):
            helper = self._register_background(
                threading.Thread(target=_quietly(hard_stop), name=f"hard-stop-{live.run_id}", daemon=True)
            )
            helper.start()
            helper.join(timeout=10.0)
        # The blocked call usually returns once its process tree dies. If it does
        # not, the supervisor still has to close the run itself - a hung thread
        # must never leave a task looking alive forever.
        deadline = time.time() + 15.0
        while time.time() < deadline:
            with self._lock:
                if self._live.get(live.run_id) is None:
                    return
            time.sleep(0.25)
        with self._lock:
            still_live = self._live.pop(live.run_id, None) is not None
        if still_live:
            self._finish(
                live,
                "the agent turn exceeded its time limit",
                0.0,
                failure={
                    "errorType": "AgentTimeout",
                    "error": f"agent turn exceeded {timeout_seconds:.0f}s",
                    "classification": "timeout",
                    "traceback": "",
                },
            )

    def _run(self, live: _LiveAgent, prompt: str, timeout_seconds: int) -> None:
        error: str | None = None
        failure: dict[str, Any] | None = None
        started = time.time()
        try:
            live.adapter.run_prompt(prompt)
            deadline = started + float(timeout_seconds)
            while live.adapter.is_waiting_for_confirmation() and not live.stop_requested:
                if time.time() > deadline:
                    error = "timed out while waiting for an operator decision"
                    failure = {
                        "errorType": "ApprovalTimeout",
                        "error": error,
                        "classification": "timeout",
                        "traceback": "",
                    }
                    break
                time.sleep(0.4)
            if not error and not live.stop_requested:
                verification = self._verify_outputs(live)
                live.verification = verification
                if not verification["ok"]:
                    error = str(verification["error"])
                    failure = {
                        "errorType": str(verification["errorType"]),
                        "error": str(verification["error"]),
                        "classification": str(verification["errorType"]),
                        "traceback": "",
                        "verification": verification,
                    }
        except AgentTurnFailed as exc:
            # The SDK reports run-limit and conversation errors by *state*, not by
            # raising, so this is the real terminal evidence for the turn.
            error = f"{exc.code}: {exc.detail}"
            failure = {
                "errorType": exc.code,
                "error": exc.detail,
                "classification": exc.code,
                "failureKind": exc.classification,
                "traceback": traceback.format_exc()[-4000:],
            }
            traceback.print_exc()
        except Exception as exc:  # noqa: BLE001 - a failed turn is data, not a crash
            _log.debug("suppressed exception at %s:%d: %s", __name__, 537, sys.exc_info()[1])
            error = f"{type(exc).__name__}: {exc}"
            failure = {
                "errorType": type(exc).__name__,
                "error": str(exc),
                "classification": "exception",
                "traceback": traceback.format_exc()[-4000:],
            }
            traceback.print_exc()
        finally:
            try:
                live.adapter.close()
            except Exception:  # noqa: BLE001  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
                _log.debug("suppressed exception at %s:%d: %s", __name__, 549, sys.exc_info()[1])
                pass
            with self._lock:
                self._live.pop(live.run_id, None)
            live.failure = failure
            self._finish(live, error, round(time.time() - started, 2), failure=failure)

    def _verify_outputs(self, live: _LiveAgent) -> dict[str, Any]:
        """Verify the expected deliverables and the write scope of one turn."""
        workspace = live.workspace
        expected = list(live.expected_outputs)
        results: list[dict[str, Any]] = []
        failures: list[str] = []
        for name in expected:
            try:
                exact = workspace_policy.safe_child(workspace, name)
            except ValueError as error:
                failures.append(f"{name}: {error}")
                results.append({"name": name, "ok": False, "reason": str(error)})
                continue
            candidate = exact
            if not candidate.is_file():
                base = Path(name).name
                matches: list[Path] = []
                for path in workspace.rglob(base):
                    rel_parts = path.relative_to(workspace).parts
                    if any(part in workspace_policy.IGNORED_PARTS for part in rel_parts):
                        continue
                    if path.is_file():
                        matches.append(path)
                if len(matches) == 1:
                    candidate = matches[0]
                elif len(matches) > 1:
                    failures.append(
                        f"{name}: {len(matches)} candidate files found in the private workspace; refusing to guess"
                    )
                    results.append({"name": name, "ok": False, "reason": "ambiguous matches"})
                    continue
            if not candidate.is_file():
                failures.append(f"{name}: file not found in {workspace}")
                results.append(
                    {
                        "name": name,
                        "ok": False,
                        "reason": "file not found",
                        "workspace": str(workspace),
                    }
                )
                continue
            checked = workspace_policy.verify_deliverable(candidate)
            checked["name"] = name
            checked["rel"] = workspace_policy.rel_posix(candidate, live.project_root)
            results.append(checked)
            if not checked["ok"]:
                failures.append(f"{name}: {checked['reason']}")

        violations: list[str] = []
        if live.enforce_write_scope:
            after = workspace_policy.snapshot(live.project_root)
            agents_prefix = f"{workspace_policy.WORKSPACE_DIR}/{workspace_policy.AGENTS_DIR}"
            allowed_prefix = workspace_policy.rel_posix(workspace, live.project_root)
            for rel in workspace_policy.changed_paths(live.before_snapshot, after):
                if workspace_policy.is_under(rel, allowed_prefix):
                    continue
                # A different parallel agent owns its own private tree; another
                # node's writes there are not this node's violation.
                if workspace_policy.is_under(rel, agents_prefix):
                    continue
                violations.append(rel)

        if failures:
            missing = any("not found" in item for item in failures)
            error_type = "OutputMissing" if missing else "OutputInvalid"
            return {
                "ok": False,
                "errorType": error_type,
                "error": error_type + ": " + "; ".join(failures),
                "expected": expected,
                "outputs": results,
                "violations": violations,
            }
        if violations:
            return {
                "ok": False,
                "errorType": "WorkspaceViolation",
                "error": "writes outside the agent's private workspace: " + ", ".join(violations),
                "expected": expected,
                "outputs": results,
                "violations": violations,
            }
        primary = ""
        for item in results:
            if item.get("ok") and item.get("rel"):
                primary = str(item["rel"])
                break
        live.output_file = primary
        return {
            "ok": True,
            "expected": expected,
            "outputs": results,
            "outputFile": primary,
            "violations": violations,
        }

    def _finish(
        self,
        live: _LiveAgent,
        error: str | None,
        elapsed: float,
        *,
        failure: dict[str, Any] | None = None,
    ) -> None:
        if live.finished:
            return  # a terminal event was already written for this run
        live.finished = True
        if live.stop_requested:
            return  # the cancel path already wrote the terminal events
        if error or live.timed_out:
            failure = dict(failure or live.failure or {})
            failure.setdefault("errorType", "AgentError")
            failure.setdefault("error", error or "the agent turn exceeded its time limit")
            if live.timed_out:
                failure["classification"] = "timeout"
            failure.setdefault("classification", "error")
            failure.setdefault("traceback", "")
            payload: dict[str, Any] = {
                "error": error or failure["error"],
                "errorType": failure["errorType"],
                "classification": failure["classification"],
                "traceback": failure.get("traceback") or "",
                "elapsedS": elapsed,
            }
            if failure.get("failureKind") is not None:
                payload["failureKind"] = failure["failureKind"]
            if failure.get("verification") is not None:
                payload["verification"] = failure["verification"]
            if live.expected_outputs:
                payload["expectedOutputFiles"] = list(live.expected_outputs)
                payload["workspace"] = str(live.workspace)
            live.recorder.record("task.failed", payload)
            if self._transition_task(live.task_id, "failed", error=failure["error"]):
                self.store.update_run(live.run_id, state="failed", error=failure["error"])
        else:
            verification = live.verification or {}
            outputs = list(verification.get("outputs") or [])
            payload: dict[str, Any] = {
                "elapsedS": elapsed,
                "outputFile": live.output_file or verification.get("outputFile") or "",
                "expectedOutputFiles": list(live.expected_outputs),
                "outputs": outputs,
                "workspace": str(live.workspace),
            }
            live.recorder.record("task.completed", payload)
            for item in outputs:
                if not item.get("ok") or not item.get("sha256") or not item.get("rel"):
                    continue
                try:
                    self.store.upsert_artifact(
                        live.project_id,
                        str(item["rel"]),
                        sha256=str(item["sha256"]),
                        size_bytes=int(item.get("bytes") or 0),
                        mime="text/markdown" if str(item["rel"]).lower().endswith(".md") else "application/octet-stream",
                        task_id=live.task_id,
                        run_id=live.run_id,
                        source_event="agent.task.completed",
                    )
                except Exception as exc:  # noqa: BLE001 - indexing must not lose the turn
                    _log.debug("suppressed exception at %s:%d: %s", __name__, 716, sys.exc_info()[1])
                    live.recorder.record(
                        "runtime.log",
                        {"level": "warning", "message": f"artifact index failed: {type(exc).__name__}: {exc}"},
                    )
            if self._transition_task(live.task_id, "completed"):
                self.store.update_run(live.run_id, state="completed")

    def _transition_task(
        self, task_id: str, target: str, *, error: str | None = None
    ) -> bool:
        """Move a task to ``target`` unless it already reached a terminal state.

        ``failed -> completed`` is the exact regression RC5 shipped: a late
        completion callback could overwrite a failure that was already persisted.
        Terminal states are immutable, so such an attempt is logged and dropped
        instead of being written.
        """
        try:
            current = str(self.store.get_task(task_id).get("state") or "")
        except Exception:  # noqa: BLE001 - an unknown task has nothing to update
            _log.debug("suppressed exception at %s:%d: %s", __name__, 736, sys.exc_info()[1])
            return False
        if current in TERMINAL_TASK_STATES:
            if current != target:
                try:
                    self.store.append_events(
                        [
                            {
                                "task_id": task_id,
                                "run_id": "",
                                "type": "runtime.log",
                                "payload": {
                                    "level": "warning",
                                    "message": f"refused terminal transition {current} -> {target}",
                                },
                            }
                        ]
                    )
                except Exception:  # noqa: BLE001 - logging must not mask the guard
                    _log.debug("suppressed exception at %s:%d: %s", __name__, 754, sys.exc_info()[1])
                    pass
            return False
        try:
            self.store.set_task_state(task_id, target, error=error)
            return True
        except Exception as exc:  # noqa: BLE001 - a lost race must not crash the runner
            _log.debug("suppressed exception at %s:%d: %s", __name__, 760, sys.exc_info()[1])
            try:
                self.store.append_events(
                    [
                        {
                            "task_id": task_id,
                            "run_id": "",
                            "type": "runtime.log",
                            "payload": {
                                "level": "error",
                                "message": f"task transition to {target} failed: {type(exc).__name__}: {exc}",
                            },
                        }
                    ]
                )
            except Exception:  # noqa: BLE001  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
                _log.debug("suppressed exception at %s:%d: %s", __name__, 775, sys.exc_info()[1])
                pass
            return False

    def _require(self, run_id: str) -> _LiveAgent:
        with self._lock:
            live = self._live.get(run_id)
        if live is None:
            raise AgentError(f"run {run_id} is not live")
        return live

    def approve(self, run_id: str) -> dict[str, Any]:
        live = self._require(run_id)
        live.adapter.approve_and_continue()
        return {"runId": run_id, "approved": True, "state": "running"}

    def deny(self, run_id: str, note: str = "operator denied the pending action") -> dict[str, Any]:
        live = self._require(run_id)
        live.adapter.reject_pending(note)
        return {"runId": run_id, "denied": True, "state": "running"}

    def cancel(self, run_id: str, reason: str = "operator cancelled the agent run") -> dict[str, Any]:
        """Ask the run to stop and return immediately.

        Measured in this phase: ``LocalConversation.interrupt()`` can block for as
        long as the in-flight model call lasts (the SDK holds an internal lock for
        the duration of ``run()``). Calling it on the request thread therefore made
        ``POST /v1/agent/runs/<id>/cancel`` hang for minutes. The stop work now runs
        on a worker thread; the caller gets ``cancelling`` and the terminal event
        (``task.cancelled`` or ``task.cancellation_failed``) arrives on the stream.
        """
        live = self._require(run_id)
        if live.stop_requested:
            return {"runId": run_id, "cancelled": True, "state": "cancelling", "duplicate": True}
        live.stop_requested = True
        live.recorder.record("task.interrupted", {"reason": reason})
        try:
            current = str(self.store.get_task(live.task_id).get("state") or "")
            if current not in TERMINAL_TASK_STATES:
                self.store.set_task_state(live.task_id, "cancelling")
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
            _log.debug("suppressed exception at %s:%d: %s", __name__, 815, sys.exc_info()[1])
            live.recorder.record(
                "runtime.log",
                {"level": "warning", "message": f"could not mark cancelling: {type(exc).__name__}: {exc}"},
            )

        worker = self._register_background(
            threading.Thread(
                target=self._cancel_worker, args=(live, reason), name=f"cancel-{run_id}", daemon=True
            )
        )
        live.cancel_worker = worker
        worker.start()
        return {"runId": run_id, "cancelled": True, "state": "cancelling"}

    def _cancel_worker(self, live: _LiveAgent, reason: str) -> None:
        run_id = live.run_id

        # Phase 1: ask the SDK first, but never trust it to be quick. Measured in
        # this phase: ``conversation.interrupt()`` blocks until the in-flight model
        # call returns (the SDK holds an internal lock for the whole ``run()``), so
        # calling it inline made the stop take minutes. We signal it on a helper
        # thread and stop waiting after a short slice.
        interrupt = getattr(live.adapter, "interrupt", None)
        helper = self._register_background(
            threading.Thread(
                target=_quietly(interrupt if callable(interrupt) else (lambda: None)),
                name=f"interrupt-{run_id}",
                daemon=True,
            )
        )
        helper.start()
        helper.join(timeout=4.0)

        survivors = sorted(track_owned(live) - live.baseline)
        deadline = time.time() + GRACE_SECONDS
        while time.time() < deadline and survivors:
            time.sleep(0.25)
            survivors = [pid for pid in survivors if pid_alive(pid)]
        graceful = not survivors

        # Phase 1b: the polite signal does not reach a running command, so kill the
        # tool processes we own directly. This is the same tree the SDK's
        # WindowsTerminal would kill; doing it here keeps the stop deterministic.
        kill_owned(live)
        survivors = _survivors(sorted(live.owned - live.baseline))
        deadline = time.time() + 5.0
        while time.time() < deadline:
            survivors = _survivors(survivors)
            if not survivors:
                break
            time.sleep(0.25)

        # Phase 2: hard stop the whole tree.
        if survivors:
            hard = self._register_background(
                threading.Thread(target=_quietly(live.adapter.hard_stop), name=f"hardstop-{run_id}", daemon=True)
            )
            hard.start()
            hard.join(timeout=10.0)
            deadline = time.time() + 10.0
            while time.time() < deadline:
                survivors = [pid for pid in survivors if pid_alive(pid)]
                if not survivors:
                    break
                time.sleep(0.25)

        if live.thread is not None and live.thread is not threading.current_thread():
            live.thread.join(timeout=5.0)

        terminated = sorted(live.baseline - python_children())
        if survivors:
            live.recorder.record(
                "task.cancellation_failed",
                {
                    "reason": reason,
                    "survivors": survivors,
                    "terminated_pids": terminated,
                    "graceful": graceful,
                    "message": "stop was requested but these processes are still alive",
                },
            )
            self._transition_task(live.task_id, "failed_cancellation")
            state = "failed_cancellation"
        else:
            live.recorder.record(
                "task.cancelled", {"reason": reason, "terminated_pids": terminated, "graceful": graceful}
            )
            self._transition_task(live.task_id, "cancelled")
            state = "cancelled"
        self.store.update_run(run_id, state=state)
        with self._lock:
            self._live.pop(run_id, None)

    def shutdown(self, reason: str = "harness shutting down") -> None:
        """Stop every live run and wait for its background threads to exit.

        RC11.7: the main thread closes the SQLite connection right after this
        returns. If a background thread (worker / watchdog / cancel / interrupt /
        hard-stop) is still writing, it would execute against a closed native
        SQLite handle and crash the process with an access violation. So shutdown
        first marks the recorder closed (late writes are dropped), cancels every
        run, then joins every tracked background thread before returning.

        The join budget is a single shared 30s deadline, not a per-thread one:
        every cancel phase is itself bounded (interrupt slice 4s + process-tree
        grace 6s + kill wait 5s + hard-stop slice 10s), so a handful of runs
        normally drain well inside the window. If the budget runs out, the
        remaining threads are left alive but harmless: they are daemon threads
        (never block interpreter exit) and any late *event* write is dropped by
        the recorder's ``_closed`` guard. The only unguarded writes left on that
        path are the terminal task-state transitions inside ``_cancel_worker``,
        which race interpreter exit only when a run is wedged past every
        bounded phase - accepted as vanishingly rare rather than risking a
        shutdown that never returns.
        """
        # Stop accepting new writes from any background thread immediately.
        self._closed.set()
        with self._lock:
            run_ids = list(self._live)
        for run_id in run_ids:
            try:
                self.cancel(run_id, reason)
            except Exception:  # noqa: BLE001  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
                _log.debug("suppressed exception at %s:%d: %s", __name__, 938, sys.exc_info()[1])
                continue
        # Wait for all background threads to finish so none writes after close.
        deadline = time.time() + 30.0
        with self._background_lock:
            threads = list(self._background)
        current = threading.current_thread()
        for thread in threads:
            if thread is current:
                continue
            remaining = max(0.0, deadline - time.time())
            if remaining <= 0:
                break
            if thread.is_alive():
                try:
                    thread.join(timeout=remaining)
                except Exception:  # noqa: BLE001 - a stuck thread must not block exit
                    _log.debug("suppressed exception at %s:%d: %s", __name__, 954, sys.exc_info()[1])
                    pass

    def is_live(self, run_id: str) -> bool:
        with self._lock:
            return run_id in self._live
