"""Real OpenHands agent runs driven by the local harness.

The harness owns the task/run rows and the event log; the OpenHands adapter owns
the agent loop. This module is the seam: it gives the adapter a recorder that
writes straight into SQLite, so the desktop UI sees the same live stream it
already consumes for local command runs.
"""

from __future__ import annotations

import os
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Iterable

import psutil

from runtime.adapters.openhands.adapter import AdapterConfig, OpenHandsRuntimeAdapter
from runtime.harness.executor import kill_tree, pid_alive
from runtime.llm_provider import ProviderError, resolve_provider

GRACE_SECONDS = 6.0


class AgentError(RuntimeError):
    """A live agent run cannot start or cannot continue."""


class StoreRecorder:
    """Recorder interface expected by :class:`OpenHandsRuntimeAdapter`."""

    def __init__(self, store: Any, task_id: str, run_id: str) -> None:
        self.store = store
        self.task_id = task_id
        self.run_id = run_id
        self._lock = threading.Lock()

    @property
    def last_seq(self) -> int:
        return int(self.store.last_seq(self.task_id))

    def _append(self, rows: list[dict[str, Any]]) -> int:
        if not rows:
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
    ) -> None:
        self.store = store
        self.provider_factory = provider_factory
        self.adapter_factory = adapter_factory
        self._live: dict[str, _LiveAgent] = {}
        self._lock = threading.Lock()

    def start(
        self,
        project_id: str,
        title: str,
        prompt: str,
        *,
        approval_mode: str = "auto",
        max_iterations: int = 8,
        timeout_seconds: int = 900,
    ) -> dict[str, Any]:
        project = self.store.get_project(project_id)
        root = Path(project["root"])
        root.mkdir(parents=True, exist_ok=True)
        try:
            provider = self.provider_factory()
            api_key = provider.require_key()
        except ProviderError as error:
            raise AgentError(str(error)) from error

        task = self.store.add_task(project_id, title or "Agent task", kind="agent")
        attempt = self.store.next_attempt(task["task_id"])
        run = self.store.add_run(task["task_id"], attempt, prompt, str(root), state="queued")
        task_id, run_id = task["task_id"], run["run_id"]

        recorder = StoreRecorder(self.store, task_id, run_id)
        recorder.record("task.created", {"goal": prompt, "workspace": str(root), "kind": "agent"})
        recorder.record("task.input", {"text": prompt, "sender": "operator"})
        self.store.set_task_state(task_id, "queued")

        config = AdapterConfig(
            workspace=root,
            model=provider.model if "/" in provider.model else f"openai/{provider.model}",
            base_url=provider.base_url,
            api_key=api_key,
            max_iterations_per_run=max(int(max_iterations), 1),
            confirmation="always" if approval_mode == "always" else "never",
            state_dir=root / ".rf",
            persistence_dir=root / ".rf" / "conversation",
        )
        adapter = self.adapter_factory(config, recorder, task_id)
        adapter.build()

        live = _LiveAgent(task_id, run_id, adapter, recorder)
        live.baseline = python_children()
        with self._lock:
            self._live[run_id] = live

        recorder.record("task.started", {"approval_mode": approval_mode, "timeout_seconds": timeout_seconds})
        self.store.set_task_state(task_id, "running")
        self.store.update_run(run_id, state="running")

        thread = threading.Thread(
            target=self._run, args=(live, prompt, timeout_seconds), name=f"agent-{run_id}", daemon=True
        )
        live.thread = thread
        thread.start()
        return {"taskId": task_id, "runId": run_id, "state": "running", "approvalMode": approval_mode}

    def _run(self, live: _LiveAgent, prompt: str, timeout_seconds: int) -> None:
        error: str | None = None
        started = time.time()
        try:
            live.adapter.run_prompt(prompt)
            deadline = started + float(timeout_seconds)
            while live.adapter.is_waiting_for_confirmation() and not live.stop_requested:
                if time.time() > deadline:
                    error = "timed out while waiting for an operator decision"
                    break
                time.sleep(0.4)
        except Exception as exc:  # noqa: BLE001 - a failed turn is data, not a crash
            error = f"{type(exc).__name__}: {exc}"
            trace = traceback.format_exc()[-4000:]
            traceback.print_exc()
            self._traceback = trace
        finally:
            try:
                live.adapter.close()
            except Exception:  # noqa: BLE001
                pass
            with self._lock:
                self._live.pop(live.run_id, None)
            self._finish(live, error, round(time.time() - started, 2))

    def _finish(self, live: _LiveAgent, error: str | None, elapsed: float) -> None:
        if live.stop_requested:
            return  # the cancel path already wrote the terminal events
        if error:
            live.recorder.record(
                "task.failed",
                {"error": error, "elapsedS": elapsed, "traceback": getattr(self, "_traceback", "")},
            )
            self.store.set_task_state(live.task_id, "failed")
            self.store.update_run(live.run_id, state="failed")
        else:
            live.recorder.record("task.completed", {"elapsedS": elapsed})
            self.store.set_task_state(live.task_id, "completed")
            self.store.update_run(live.run_id, state="completed")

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
        self.store.set_task_state(live.task_id, "cancelling")

        worker = threading.Thread(
            target=self._cancel_worker, args=(live, reason), name=f"cancel-{run_id}", daemon=True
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
        helper = threading.Thread(target=_quietly(live.adapter.interrupt), name=f"interrupt-{run_id}", daemon=True)
        helper.start()
        helper.join(timeout=4.0)

        survivors = sorted(python_children() - live.baseline)
        deadline = time.time() + GRACE_SECONDS
        while time.time() < deadline and survivors:
            time.sleep(0.25)
            survivors = [pid for pid in survivors if pid_alive(pid)]
        graceful = not survivors

        # Phase 1b: the polite signal does not reach a running command, so kill the
        # tool processes we own directly. This is the same tree the SDK's
        # WindowsTerminal would kill; doing it here keeps the stop deterministic.
        survivors = _survivors(survivors)
        for pid in survivors:
            kill_tree(pid)
        deadline = time.time() + 5.0
        while time.time() < deadline:
            survivors = _survivors(survivors)
            if not survivors:
                break
            time.sleep(0.25)

        # Phase 2: hard stop the whole tree.
        if survivors:
            hard = threading.Thread(target=_quietly(live.adapter.hard_stop), name=f"hardstop-{run_id}", daemon=True)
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
            self.store.set_task_state(live.task_id, "failed_cancellation")
            state = "failed_cancellation"
        else:
            live.recorder.record(
                "task.cancelled", {"reason": reason, "terminated_pids": terminated, "graceful": graceful}
            )
            self.store.set_task_state(live.task_id, "cancelled")
            state = "cancelled"
        self.store.update_run(run_id, state=state)
        with self._lock:
            self._live.pop(run_id, None)

    def shutdown(self, reason: str = "harness shutting down") -> None:
        with self._lock:
            run_ids = list(self._live)
        for run_id in run_ids:
            try:
                self.cancel(run_id, reason)
            except Exception:  # noqa: BLE001
                continue

    def is_live(self, run_id: str) -> bool:
        with self._lock:
            return run_id in self._live
