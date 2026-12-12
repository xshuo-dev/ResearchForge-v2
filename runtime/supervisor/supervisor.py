"""TaskSupervisor: task identity, event sequencing, lifecycle and cancellation.

Scope (deliberate, per P0-B requirements)
-----------------------------------------
In scope:
  * issue a stable task id (``task_<12 hex>``);
  * own the gapless, monotonically increasing event sequence per task;
  * enforce the lifecycle state machine from :mod:`runtime.supervisor.state`;
  * persist every event as JSONL so a run can be audited offline;
  * detect files the run created and emit ``artifact.created`` with a sha256;
  * cancel a task: run registered teardown hooks *and verify* that the runtime
    process tree is gone before the task is marked cancelled.

Out of scope (explicitly not built in P0): scheduling, queues, retries, multi
task concurrency policies, persistence to a database, UI.
"""

from __future__ import annotations
import logging
import sys

import json
import os
import threading

import psutil
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Callable, Iterable

from runtime.adapters.openhands.events import (
    RuntimeEvent,
    artifact_event,
    known_files,
    now_iso,
    sniff_mime,
)
from runtime.supervisor.state import TERMINAL_STATES, TaskState, ensure_transition

CST = timezone(timedelta(hours=8))



_log = logging.getLogger(__name__)
class EventRecorder:
    """Allocates ``seq`` per task and appends ``rf.task.event.v1`` records.

    Thread-safe: the OpenHands SDK can emit events from worker threads, and a
    duplicated or out-of-order ``seq`` would silently corrupt the audit trail.
    """

    def __init__(self, task_id: str, jsonl_path: Path | None = None) -> None:
        self.task_id = task_id
        self._seq = 0
        self._lock = threading.Lock()
        self._events: list[RuntimeEvent] = []
        self._jsonl_path = jsonl_path
        if jsonl_path is not None:
            jsonl_path.parent.mkdir(parents=True, exist_ok=True)
            jsonl_path.write_text("", encoding="utf-8")

    def record(
        self,
        rf_type: str,
        payload: dict[str, Any] | None = None,
        *,
        raw_event_type: str | None = None,
        raw_event_id: str | None = None,
    ) -> RuntimeEvent:
        with self._lock:
            self._seq += 1
            event = RuntimeEvent(
                type=rf_type,
                task_id=self.task_id,
                seq=self._seq,
                payload=payload or {},
                raw_event_type=raw_event_type,
                raw_event_id=raw_event_id,
            )
            self._events.append(event)
            if self._jsonl_path is not None:
                with self._jsonl_path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(event.to_json(), ensure_ascii=False) + "\n")
            return event

    def record_many(self, events: Iterable[RuntimeEvent]) -> list[RuntimeEvent]:
        """Append pre-built events, re-stamping their seq from this recorder."""
        out = []
        for event in events:
            out.append(
                self.record(
                    event.type,
                    event.payload,
                    raw_event_type=event.raw_event_type,
                    raw_event_id=event.raw_event_id,
                )
            )
        return out

    @property
    def events(self) -> list[RuntimeEvent]:
        with self._lock:
            return list(self._events)

    @property
    def last_seq(self) -> int:
        with self._lock:
            return self._seq


@dataclass
class Task:
    id: str
    goal: str
    workspace: Path
    state: TaskState = TaskState.PENDING
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)
    recorder: EventRecorder = field(init=False)
    artifacts: dict[str, dict[str, Any]] = field(default_factory=dict)
    usage: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    cancel_reason: str | None = None
    terminated_pids: list[int] = field(default_factory=list)
    tracked_pids: list[int] = field(default_factory=list)
    on_cancel: list[Callable[[], None]] = field(default_factory=list)
    on_hard_stop: list[Callable[[], None]] = field(default_factory=list)
    _baseline: dict[str, tuple[int, int]] = field(default_factory=dict)
    _lock: threading.RLock = field(default_factory=threading.RLock)

    def __post_init__(self) -> None:
        jsonl = self.workspace / "execution.log"
        self.recorder = EventRecorder(self.id, jsonl)

    def snapshot(self) -> dict[str, Any]:
        return {
            "task_id": self.id,
            "goal": self.goal,
            "workspace": str(self.workspace),
            "state": self.state.value,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "event_count": len(self.recorder.events),
            "last_seq": self.recorder.last_seq,
            "artifacts": self.artifacts,
            "usage": self.usage,
            "error": self.error,
            "cancel_reason": self.cancel_reason,
            "terminated_pids": self.terminated_pids,
        }


class TaskSupervisor:
    """Creates tasks, records their lifecycle, and stops them for real."""

    def __init__(self, artifact_root: Path | None = None) -> None:
        self._tasks: dict[str, Task] = {}
        self._lock = threading.RLock()
        self.artifact_root = artifact_root

    # ------------------------------------------------------------------ tasks
    def create_task(self, goal: str, workspace: Path) -> Task:
        task_id = f"task_{uuid.uuid4().hex[:12]}"
        workspace.mkdir(parents=True, exist_ok=True)
        task = Task(id=task_id, goal=goal, workspace=workspace)
        task._baseline = known_files(workspace)
        with self._lock:
            self._tasks[task_id] = task
        task.recorder.record(
            "task.created", {"goal": goal, "workspace": str(workspace)}
        )
        return task

    def get(self, task_id: str) -> Task:
        try:
            return self._tasks[task_id]
        except KeyError as exc:
            raise KeyError(f"unknown task {task_id}") from exc

    @property
    def tasks(self) -> list[Task]:
        with self._lock:
            return list(self._tasks.values())

    # -------------------------------------------------------------- lifecycle
    def transition(self, task: Task, dst: TaskState, **meta: Any) -> None:
        ensure_transition(task.id, task.state, dst)
        prev = task.state
        with task._lock:
            task.state = dst
            task.updated_at = now_iso()
        task.recorder.record(
            "runtime.log",
            {
                "level": "info",
                "message": f"state {prev.value} -> {dst.value}",
                "from": prev.value,
                "to": dst.value,
                **meta,
            },
            raw_event_type="supervisor.transition",
        )

    def start(self, task: Task) -> None:
        self.transition(task, TaskState.RUNNING)
        task.recorder.record("task.started", {})

    def complete(self, task: Task, iteration: int | None = None) -> None:
        self.scan_artifacts(task)
        self.transition(task, TaskState.COMPLETED, iteration=iteration)
        task.recorder.record(
            "task.completed",
            {
                "status": "completed",
                "iterations": iteration,
                "artifacts": sorted(task.artifacts),
                "usage": task.usage,
            },
        )

    def fail(self, task: Task, error: str, classification: str | None = None) -> None:
        task.error = error
        if task.state not in TERMINAL_STATES:
            self.transition(task, TaskState.FAILED, error=error)
        task.recorder.record(
            "task.failed", {"error": error, "classification": classification}
        )

    def cancel(self, task: Task, reason: str = "operator cancelled", grace_seconds: float = 2.0) -> list[int]:
        """Stop a task for real.

        Cancellation is two-stage, because on Windows the graceful SDK call alone
        does not stop work that is already executing (measured on P0-B: a blocking
        terminal command kept running for its full remaining 298 s after
        ``conversation.interrupt()``):

        1. ``on_cancel`` hooks -- the graceful request (interrupt the agent loop).
        2. after ``grace_seconds``, ``on_hard_stop`` hooks -- force the runtime to
           close, which tears down the terminal session and kills its process tree.

        The whole tree is verified dead before ``task.cancelled`` is recorded, and
        the recorded ``terminated_pids`` is the evidence that a real stop happened.
        If any tracked pid (or a descendant of it) is still alive afterwards the
        task is moved to ``FAILED_CANCELLATION`` and ``task.cancellation_failed``
        is recorded: a stop that did not stop must never look like a clean cancel.
        """
        if task.state in TERMINAL_STATES:
            return []
        task.cancel_reason = reason
        task.recorder.record("task.interrupted", {"reason": reason})
        for hook in task.on_cancel:
            try:
                hook()
            except Exception as exc:  # noqa: BLE001 - teardown must not mask the stop
                _log.debug("suppressed exception at %s:%d: %s", __name__, 253, sys.exc_info()[1])
                task.recorder.record(
                    "runtime.log",
                    {"level": "warning", "message": f"cancel hook failed: {exc!r}"},
                )
        if task.on_hard_stop:
            if grace_seconds:
                time.sleep(grace_seconds)
            for hook in task.on_hard_stop:
                try:
                    hook()
                except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
                    _log.debug("suppressed exception at %s:%d: %s", __name__, 264, sys.exc_info()[1])
                    task.recorder.record(
                        "runtime.log",
                        {"level": "warning", "message": f"hard stop hook failed: {exc!r}"},
                    )
        terminated = list(task.terminated_pids)
        survivors = _wait_for_exit(task.tracked_pids)
        if task.state not in TERMINAL_STATES:
            target = TaskState.FAILED_CANCELLATION if survivors else TaskState.CANCELLED
            self.transition(task, target, reason=reason)
        if survivors:
            task.recorder.record(
                "task.cancellation_failed",
                {
                    "reason": reason,
                    "survivors": survivors,
                    "terminated_pids": terminated,
                    "message": "stop was requested but these processes are still alive",
                },
            )
        else:
            task.recorder.record(
                "task.cancelled", {"reason": reason, "terminated_pids": terminated}
            )
        return terminated

    # -------------------------------------------------------------- artifacts
    def scan_artifacts(self, task: Task) -> list[dict[str, Any]]:
        """Emit ``artifact.created`` for files that appeared since the baseline."""
        current = known_files(task.workspace)
        created: list[dict[str, Any]] = []
        for rel, (size, mtime_ns) in current.items():
            previous = task._baseline.get(rel)
            if previous == (size, mtime_ns):
                continue
            try:
                data = (task.workspace / rel).read_bytes()
            except OSError:
                continue
            if previous is not None and previous[0] == len(data) and rel in task.artifacts:
                continue
            event = artifact_event(task.id, 0, rel, data, mime=sniff_mime(rel))
            task.recorder.record_many([event])
            task.artifacts[rel] = event.payload
            created.append(event.payload)
            task._baseline[rel] = (size, mtime_ns)
        return created

    # -------------------------------------------------------------- reporting
    def write_snapshot(self, task: Task, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(task.snapshot(), indent=2, ensure_ascii=False), encoding="utf-8"
        )


def _surviving_pids(pids: list[int]) -> list[int]:
    """PIDs (plus descendants) that are still running."""
    alive: set[int] = set()
    for pid in pids:
        if pid_alive(pid):
            alive.add(pid)
        try:
            proc = psutil.Process(pid)
        except psutil.Error:
            continue
        try:
            children = proc.children(recursive=True)
        except psutil.Error:
            # the process exited between the liveness check and this walk
            continue
        for child in children:
            if pid_alive(child.pid):
                alive.add(child.pid)
    return sorted(alive)


def _wait_for_exit(pids: list[int], timeout: float = 5.0, interval: float = 0.05) -> list[int]:
    """Give the OS a moment to reap killed processes, then report survivors.

    ``taskkill /F`` returns before the kernel has torn every handle down, so an
    immediate check would report a false "still alive". Polling briefly keeps the
    verdict honest without pretending a live process is gone.
    """
    deadline = time.monotonic() + timeout
    survivors = _surviving_pids(pids)
    while survivors and time.monotonic() < deadline:
        time.sleep(interval)
        survivors = _surviving_pids(pids)
    return survivors


def pid_alive(pid: int) -> bool:
    """True only if the process exists and is not a zombie."""
    try:
        proc = psutil.Process(pid)
        return proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def kill_descendants(pid: int) -> list[int]:
    """Terminate every descendant of ``pid`` and return the pids that died.

    Used as the *verifier* after the runtime's own teardown: if the agent left an
    orphan (a background python, a spawned child), the supervisor kills it here
    and records the pids, so RT-04 ("stop the real process tree, no surviving
    descendants") is proven rather than assumed.
    """
    try:
        import psutil  # type: ignore
    except ImportError:  # pragma: no cover - psutil ships with the SDK closure
        return []

    killed: list[int] = []
    try:
        parent = psutil.Process(pid)
    except psutil.Error:
        return killed
    children = parent.children(recursive=True)
    for child in children:
        try:
            if child.is_running():
                child.kill()
                killed.append(child.pid)
        except psutil.Error:
            continue
    psutil.wait_procs(children, timeout=10)
    killed.extend([c.pid for c in children if not _alive(c)])
    return sorted(set(killed))


def _alive(proc: Any) -> bool:
    try:
        return proc.is_running() and proc.status() != "zombie"
    except Exception:  # noqa: BLE001  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
        _log.debug("suppressed exception at %s:%d: %s", __name__, 399, sys.exc_info()[1])
        return False
