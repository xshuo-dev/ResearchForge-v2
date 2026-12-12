"""Run orchestration for the local harness (P1-01, P1-06, P1-07, P1-08, P1-11).

A *run* is one attempt at executing one command inside one project. The
supervisor's state machine is the authority (see ``runtime/supervisor/state.py``)
and every transition is written to the event log as ``rf.task.event.v1``.

Nothing here calls a model. The runner exists so the real-time event pipeline
can be exercised - and verified - with a genuine process, not a mock.
"""

from __future__ import annotations
import logging
import sys

import hashlib
import mimetypes
import os
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from runtime.harness.executor import ExecResult, LocalExecutor, kill_tree, now_iso, pid_alive
from runtime.harness.policy import (
    PolicyDecision,
    PolicyError,
    check_command,
    quote_command,
    resolve_inside,
    split_command,
)
from runtime.supervisor.state import ALLOWED, TaskState, ensure_transition

SCHEMA = "rf.task.event.v1"
MAX_EVENTS_PER_APPEND = 500



_log = logging.getLogger(__name__)
class RunError(Exception):
    """Raised for requests the harness refuses outright."""


#: The store keeps the lifecycle words from the v6 contract (created/queued);
#: the supervisor owns the authoritative state enum. These aliases bridge them
#: without rewriting either vocabulary.
_STATE_ALIASES = {
    "created": TaskState.PENDING,
    "queued": TaskState.PENDING,
}


def to_task_state(value: str) -> TaskState:
    if value in _STATE_ALIASES:
        return _STATE_ALIASES[value]
    return TaskState(value)


@dataclass
class _Live:
    task_id: str
    cancel_event: threading.Event
    thread: threading.Thread
    decision: PolicyDecision
    approval_event: threading.Event
    approval_result: str | None = None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 256), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sniff(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(path.name)
    if path.suffix.lower() == ".png":
        return "image/png"
    if path.suffix.lower() == ".csv":
        return "text/csv"
    if path.suffix.lower() == ".md":
        return "text/markdown"
    if path.suffix.lower() == ".py":
        return "text/x-python"
    if path.suffix.lower() == ".log":
        return "application/x-ndjson"
    return guessed or "application/octet-stream"


class HarnessRunner:
    """Owns live runs. Safe to share between HTTP handler threads."""

    def __init__(self, store, executor: LocalExecutor | None = None):
        self.store = store
        self.executor = executor or LocalExecutor()
        self._live: dict[str, _Live] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ events
    def _emit(self, task_id: str, run_id: str, events: list[tuple[str, dict]]) -> list[dict]:
        base = self.store.last_seq(task_id)
        rows = []
        for offset, (kind, payload) in enumerate(events, start=1):
            rows.append(
                {
                    "task_id": task_id,
                    "run_id": run_id,
                    "seq": base + offset,
                    "ts": now_iso(),
                    "type": kind,
                    "source_runtime": "harness",
                    "source_raw_event_type": None,
                    "source_raw_event_id": None,
                    "payload": payload,
                }
            )
        self.store.append_events(rows[:MAX_EVENTS_PER_APPEND])
        return rows

    def _transition(self, task_id: str, run_id: str, target: TaskState) -> None:
        task = self.store.get_task(task_id)
        current = to_task_state(task["state"])
        if current == target:
            return
        ensure_transition(task_id, current, target)
        self.store.set_task_state(task_id, target.value)
        if run_id:
            self.store.update_run(run_id, state=target.value)

    # -------------------------------------------------------------------- API
    def _shell_enabled(self) -> bool:
        """Whether the operator opted into generic-shell runs (RF_ALLOW_SHELL)."""
        env = os.environ.get("RF_ALLOW_SHELL", "").strip()
        if env:
            return env == "1"
        try:
            return str(self.store.get_setting("harness.allow_shell", "0") or "0") == "1"
        except Exception:  # noqa: BLE001 - never widen the policy on a store hiccup
            _log.debug("suppressed exception at %s:%d: %s", __name__, 138, sys.exc_info()[1])
            return False

    def start(
        self,
        *,
        project_id: str,
        title: str,
        argv: list[str],
        approval_mode: str = "auto",
        timeout_seconds: float = 120.0,
        task_id: str | None = None,
    ) -> dict[str, Any]:
        try:
            project = self.store.get_project(project_id)
        except Exception as exc:  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
            _log.debug("suppressed exception at %s:%d: %s", __name__, 153, sys.exc_info()[1])
            raise RunError(f"unknown project: {project_id}") from exc
        root = Path(project["root"]).resolve()
        root.mkdir(parents=True, exist_ok=True)

        try:
            decision = check_command(
                argv,
                project_root=root,
                allow_shell=self._shell_enabled(),
            )
        except PolicyError as exc:
            raise RunError(str(exc)) from exc

        if task_id is None:
            task = self.store.add_task(project_id, title)
            task_id = task["task_id"]
            self._emit(
                task_id,
                "",
                [
                    ("task.created", {"goal": title, "projectId": project_id}),
                    ("task.input", {"text": quote_command(argv), "sender": "operator"}),
                ],
            )
        else:
            self._emit(task_id, "", [("task.input", {"text": quote_command(argv), "sender": "operator"})])

        attempt = self.store.next_attempt(task_id)
        run = self.store.add_run(task_id, attempt, quote_command(argv), str(root))
        self.store.update_run(run_id=run["run_id"], timeout_seconds=float(timeout_seconds))
        run_id = run["run_id"]

        live = _Live(
            task_id=task_id,
            cancel_event=threading.Event(),
            thread=threading.Thread(
                target=self._run, args=(run_id,), name=f"run-{run_id}", daemon=True
            ),
            decision=decision,
            approval_event=threading.Event(),
        )
        with self._lock:
            self._live[run_id] = live

        needs_approval = decision.requires_approval or approval_mode == "always"
        self._transition(task_id, run_id, TaskState.RUNNING)
        self._emit(
            task_id,
            run_id,
            [
                (
                    "task.started",
                    {
                        "runId": run_id,
                        "attempt": attempt,
                        "argv": argv,
                        "cwd": str(root),
                        "policy": decision.as_dict(),
                    },
                )
            ],
        )

        if needs_approval:
            approval = self.store.request_approval(
                task_id, run_id, "command", {"argv": argv, "reason": decision.reason}
            )
            self._transition(task_id, run_id, TaskState.WAITING_APPROVAL)
            self._emit(
                task_id,
                run_id,
                [
                    (
                        "approval.requested",
                        {
                            "approvalId": approval["approval_id"],
                            "kind": "command",
                            "argv": argv,
                            "reason": decision.reason,
                        },
                    )
                ],
            )
        else:
            live.thread.start()

        return {"taskId": task_id, "runId": run_id, "state": self.store.get_task(task_id)["state"]}

    def approve(self, run_id: str) -> dict[str, Any]:
        run = self._require_run(run_id)
        live = self._live.get(run_id)
        if live is None:
            raise RunError("run is not live")
        pending = self.store.pending_approvals(run["task_id"])
        if not pending:
            raise RunError("no pending approval")
        approval_id = pending[0]["approval_id"]
        self.store.decide_approval(approval_id, "approved")
        self._transition(run["task_id"], run_id, TaskState.RUNNING)
        self._emit(
            run["task_id"],
            run_id,
            [("approval.granted", {"approvalId": approval_id, "kind": "command"})],
        )
        live.thread.start()
        return {"state": self.store.get_task(run["task_id"])["state"]}

    def deny(self, run_id: str, note: str = "operator denied the command") -> dict[str, Any]:
        run = self._require_run(run_id)
        pending = self.store.pending_approvals(run["task_id"])
        if not pending:
            raise RunError("no pending approval")
        approval_id = pending[0]["approval_id"]
        self.store.decide_approval(approval_id, "denied", note=note)
        self._emit(
            run["task_id"],
            run_id,
            [
                ("approval.denied", {"approvalId": approval_id, "kind": "command", "note": note}),
                ("task.failed", {"error": f"command denied: {note}", "classification": "approval"}),
            ],
        )
        self._transition(run["task_id"], run_id, TaskState.FAILED)
        with self._lock:
            self._live.pop(run_id, None)
        return {"state": self.store.get_task(run["task_id"])["state"]}

    def cancel(self, run_id: str, reason: str = "operator cancelled") -> dict[str, Any]:
        run = self._require_run(run_id)
        task_id = run["task_id"]
        with self._lock:
            live = self._live.get(run_id)

        if live is None:
            return {"cancelled": False, "reason": "run is not live", "state": self.store.get_task(task_id)["state"]}

        self._emit(task_id, run_id, [("task.interrupted", {"reason": reason})])
        live.cancel_event.set()
        live.thread.join(timeout=15)

        survivors = self._survivors(task_id, run_id)
        if survivors:
            self._emit(
                task_id,
                run_id,
                [
                    (
                        "task.cancellation_failed",
                        {
                            "reason": reason,
                            "survivors": survivors,
                            "message": "stop was requested but these processes are still alive",
                        },
                    )
                ],
            )
            self._transition(task_id, run_id, TaskState.FAILED_CANCELLATION)
        else:
            self._emit(task_id, run_id, [("task.cancelled", {"reason": reason})])
            self._transition(task_id, run_id, TaskState.CANCELLED)
        with self._lock:
            self._live.pop(run_id, None)
        return {
            "cancelled": not survivors,
            "survivors": survivors,
            "state": self.store.get_task(task_id)["state"],
        }

    def shutdown(self, reason: str = "harness shutting down") -> None:
        """Cancel every live run and wait for its thread - used on app exit."""
        for run_id in list(self._live):
            try:
                self.cancel(run_id, reason)
            except Exception:  # pragma: no cover - best effort during teardown  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
                _log.debug("suppressed exception at %s:%d: %s", __name__, 327, sys.exc_info()[1])
                pass

    def is_live(self, run_id: str) -> bool:
        return run_id in self._live

    def is_live_event(self, task_id: str) -> bool:
        """True while any run of *task_id* is still executing."""
        with self._lock:
            return any(live.task_id == task_id for live in self._live.values())

    # ---------------------------------------------------------------- internals
    def _require_run(self, run_id: str) -> dict:
        run = self.store.get_run(run_id)
        if run is None:
            raise RunError(f"unknown run: {run_id}")
        return run

    def _survivors(self, task_id: str, run_id: str) -> list[int]:
        run = self.store.get_run(run_id) or {}
        pid = run.get("pid")
        if not pid:
            return []
        if pid_alive(int(pid)):
            return [int(pid)]
        return []

    def _scan_artifacts(self, task_id: str, run_id: str, project_id: str, root: Path) -> None:
        try:
            project = self.store.get_project(project_id)
        except Exception:  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
            _log.debug("suppressed exception at %s:%d: %s", __name__, 357, sys.exc_info()[1])
            return
        seen: set[str] = set()
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            if rel.startswith(".runtime/") or "__pycache__" in rel:
                continue
            seen.add(rel)
            digest = _sha256(path)
            row = self.store.upsert_artifact(
                project_id,
                rel,
                sha256=digest,
                size_bytes=path.stat().st_size,
                mime=_sniff(path),
                task_id=task_id,
                run_id=run_id,
                source_event=None,
            )
            if row.get("created"):
                self._emit(
                    task_id,
                    run_id,
                    [
                        (
                            "artifact.created",
                            {
                                "path": rel,
                                "bytes": path.stat().st_size,
                                "sha256": digest,
                                "mime": _sniff(path),
                            },
                        )
                    ],
                )

    def _run(self, run_id: str, *_ignored) -> None:  # pragma: no cover - thread body
        run = self.store.get_run(run_id)
        if run is None:
            return
        task_id = run["task_id"]
        with self._lock:
            live = self._live.get(run_id)
        if live is None:
            return

        root = Path(run["cwd"])
        argv = split_command(str(run["command"]))
        project_id = self.store.get_task(task_id)["project_id"]
        self._emit(task_id, run_id, [("tool.started", {"toolName": "terminal", "command": argv})])

        def on_spawn(pid: int) -> None:
            self.store.update_run(run_id, pid=pid)

        result: ExecResult = self.executor.run(
            argv,
            root,
            timeout_seconds=float(run.get("timeout_seconds") or 120.0),
            cancel_event=live.cancel_event,
            on_spawn=on_spawn,
        )
        self.store.update_run(
            run_id,
            exit_code=result.exit_code,
            duration_ms=result.duration_ms,
            stdout=result.stdout,
            stderr=result.stderr,
            finished_at=result.ended_at,
            state="finished",
        )
        self._emit(
            task_id,
            run_id,
            [
                (
                    "tool.finished",
                    {
                        "toolName": "terminal",
                        "command": result.argv,
                        "exitCode": result.exit_code,
                        "durationMs": result.duration_ms,
                        "stdout": result.stdout,
                        "stderr": result.stderr,
                        "timedOut": result.timed_out,
                        "cancelled": result.cancelled,
                    },
                )
            ],
        )
        self._scan_artifacts(task_id, run_id, project_id, root)

        if result.cancelled:
            return  # cancel() owns the terminal transition
        if result.ok:
            self._emit(task_id, run_id, [("task.completed", {"exitCode": 0})])
            self._transition(task_id, run_id, TaskState.COMPLETED)
        else:
            classification = "timeout" if result.timed_out else "exit_code"
            self._emit(
                task_id,
                run_id,
                [
                    (
                        "task.failed",
                        {
                            "error": f"command failed with exit code {result.exit_code}",
                            "classification": classification,
                        },
                    )
                ],
            )
            self._transition(task_id, run_id, TaskState.FAILED)
        with self._lock:
            self._live.pop(run_id, None)
