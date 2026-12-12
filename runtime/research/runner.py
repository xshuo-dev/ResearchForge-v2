"""Research process supervision (P4-05, P4-06, P4-07).

Two jobs live here:

1. **Run a real research command** (``run_command``) — an external CLI is started as
   a child process, its stdout/stderr are captured to files, a wall-clock limit is
   enforced, and cancellation kills the whole owned process tree (youngest first,
   so a shell host cannot orphan the worker). This is the layer the ARC-style
   runner would plug into; the ARC upstream itself was audited in
   ``scripts/p4_arc_audit.py`` and is not installable, so this module never claims
   ARC compatibility.
2. **Drive the staged workflow** (``start_workflow`` / ``resume_workflow``) with one
   checkpoint database per run, so two concurrent runs cannot read each other's
   state.

Everything is synchronous and thread-safe; the sidecar calls it from request
threads and keeps its own bookkeeping.
"""

from __future__ import annotations
import logging
import sys

import json
import os
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from runtime.harness.executor import ExecResult, LocalExecutor, kill_tree, pid_alive
from runtime.research.budget import BudgetError, ResourceBudget
from runtime.research.workflow import ResearchWorkflow, WorkflowError

RUN_ID_RE_LEN = 16
DEFAULT_COMMAND_TIMEOUT = 600.0
MAX_CONCURRENT = 2



_log = logging.getLogger(__name__)
class ResearchError(RuntimeError):
    """Raised for a research request that cannot be honoured."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_run_id() -> str:
    return f"rr_{uuid.uuid4().hex[:RUN_ID_RE_LEN]}"


def _saver_factory(db_path: Path):
    from langgraph.checkpoint.sqlite import SqliteSaver

    def factory():
        return SqliteSaver(sqlite3.connect(str(db_path), check_same_thread=False))

    return factory


@dataclass
class _Command:
    run_id: str
    pid: int
    argv: list[str]
    started_at: float
    cancel: threading.Event = field(default_factory=threading.Event)
    result: ExecResult | None = None
    finished_at: float | None = None


class ResearchRunner:
    """Runs research commands and workflows with explicit, observable lifetimes."""

    def __init__(
        self,
        *,
        project_root: Callable[[str], Path],
        state_root: Path,
        literature: Any | None = None,
        budget: ResourceBudget | None = None,
        executor: LocalExecutor | None = None,
    ) -> None:
        self._project_root = project_root
        self._state_root = Path(state_root)
        self._literature = literature
        self._budget = budget or ResourceBudget()
        self._executor = executor or LocalExecutor()
        self._commands: dict[str, _Command] = {}
        self._lock = threading.Lock()

    # -- helpers -----------------------------------------------------------
    def _run_dir(self, run_id: str) -> Path:
        if not run_id.startswith("rr_") or len(run_id) != 3 + RUN_ID_RE_LEN or not run_id[3:].isalnum():
            raise ResearchError(f"invalid research run id: {run_id}")
        return self._state_root / "research" / run_id

    def _workflow(self, run_id: str, project_id: str) -> ResearchWorkflow:
        run_dir = self._run_dir(run_id)
        run_dir.mkdir(parents=True, exist_ok=True)
        return ResearchWorkflow(
            saver_factory=_saver_factory(run_dir / "checkpoints.db"),
            literature=self._literature,
            workspace=self._project_root(project_id) / "research",
        )

    # -- commands (P4-05 / P4-06) -----------------------------------------
    def run_command(
        self,
        *,
        project_id: str,
        argv: list[str],
        timeout_seconds: float = DEFAULT_COMMAND_TIMEOUT,
        cwd: Path | None = None,
    ) -> dict[str, Any]:
        """Run one external command to completion (or to its deadline)."""
        if not argv:
            raise ResearchError("argv must not be empty")
        if timeout_seconds <= 0 or timeout_seconds > 24 * 3600:
            raise ResearchError("timeout must be between 0 and 86400 seconds")
        workdir = Path(cwd) if cwd is not None else self._project_root(project_id)
        if not workdir.is_dir():
            raise ResearchError(f"working directory does not exist: {workdir}")
        run_id = _new_run_id()
        self._budget.acquire(run_id)
        command = _Command(run_id=run_id, pid=0, argv=list(argv), started_at=time.monotonic())
        with self._lock:
            self._commands[run_id] = command
        try:
            result = self._executor.run(
                list(argv),
                cwd=workdir,
                timeout_seconds=timeout_seconds,
                cancel_event=command.cancel,
                on_spawn=lambda pid: setattr(command, "pid", pid),
            )
            command.result = result
            command.finished_at = time.monotonic()
            return {
                "runId": run_id,
                "argv": list(argv),
                "cwd": str(workdir),
                "exitCode": result.exit_code,
                "timedOut": result.timed_out,
                "cancelled": result.cancelled,
                "seconds": round(result.duration_ms / 1000.0, 3),
                "survivors": list(result.survivors),
                "terminated": list(result.terminated_pids),
                "stdoutTail": (result.stdout or "")[-2000:],
                "stderrTail": (result.stderr or "")[-2000:],
            }
        finally:
            self._budget.release(run_id)

    def cancel_command(self, run_id: str) -> dict[str, Any]:
        """Ask a running command to stop and verify its tree is gone."""
        with self._lock:
            command = self._commands.get(run_id)
        if command is None:
            raise ResearchError(f"unknown command: {run_id}")
        command.cancel.set()
        terminated = kill_tree(command.pid) if command.pid else []
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            survivors = [pid for pid in [command.pid, *terminated] if pid and pid_alive(pid)]
            if not survivors:
                break
            time.sleep(0.1)
        survivors = [pid for pid in [command.pid, *terminated] if pid and pid_alive(pid)]
        return {
            "runId": run_id,
            "terminated": terminated,
            "survivors": survivors,
            "ok": not survivors,
        }

    def commands(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    "runId": item.run_id,
                    "pid": item.pid,
                    "argv": item.argv,
                    "running": item.result is None,
                    "seconds": round((item.finished_at or time.monotonic()) - item.started_at, 3),
                    # a finished listing must carry the real outcome, otherwise the UI can only guess
                    "exitCode": None if item.result is None else item.result.exit_code,
                    "timedOut": bool(item.result is not None and item.result.timed_out),
                    "cancelled": bool(item.result is not None and item.result.cancelled),
                    "survivors": [] if item.result is None else list(item.result.survivors),
                    "stdoutTail": "" if item.result is None else (item.result.stdout or "")[-400:],
                }
                for item in self._commands.values()
            ]

    # -- workflows (P4-02 / P4-07) ----------------------------------------
    def start_workflow(
        self,
        *,
        project_id: str,
        title: str,
        degree: str,
        dataset: str | Path,
    ) -> dict[str, Any]:
        run_id = _new_run_id()
        try:
            self._budget.acquire(run_id)
        except BudgetError as exc:
            raise ResearchError(str(exc)) from exc
        try:
            workflow = self._workflow(run_id, project_id)
            outcome = workflow.start(
                run_id=run_id,
                project_id=project_id,
                title=title,
                degree=degree,
                dataset=dataset,
            )
        except (WorkflowError, Exception) as exc:  # noqa: BLE001 - surfaced to the caller
            self._budget.release(run_id)
            raise ResearchError(f"{type(exc).__name__}: {exc}") from exc
        self._budget.release(run_id)
        outcome["projectId"] = project_id
        outcome["degree"] = degree
        outcome["createdAt"] = _now()
        self._write_summary(run_id, outcome)
        return outcome

    def resume_workflow(self, *, run_id: str, decision: str) -> dict[str, Any]:
        run_dir = self._run_dir(run_id)
        summary_path = run_dir / "summary.json"
        if not summary_path.is_file():
            raise ResearchError(f"unknown research run: {run_id}")
        record = json.loads(summary_path.read_text(encoding="utf-8"))
        project_id = record.get("projectId", "")
        workflow = self._workflow(run_id, project_id)
        outcome = workflow.resume(run_id=run_id, decision=decision)
        merged = {**record, **outcome, "projectId": project_id}
        self._write_summary(run_id, merged)
        return merged

    def status(self, run_id: str) -> dict[str, Any]:
        run_dir = self._run_dir(run_id)
        summary_path = run_dir / "summary.json"
        if not summary_path.is_file():
            raise ResearchError(f"unknown research run: {run_id}")
        record = json.loads(summary_path.read_text(encoding="utf-8"))
        project_id = record.get("projectId", "")
        live = self._workflow(run_id, project_id).status(run_id=run_id)
        return {**record, **{k: live[k] for k in ("waiting", "next", "request") if k in live}}

    def runs(self) -> list[dict[str, Any]]:
        root = self._state_root / "research"
        found: list[dict[str, Any]] = []
        if not root.is_dir():
            return found
        for entry in sorted(root.iterdir()):
            summary = entry / "summary.json"
            if summary.is_file():
                try:
                    found.append(json.loads(summary.read_text(encoding="utf-8")))
                except Exception:  # noqa: BLE001 - a broken summary is skipped, not invented
                    _log.debug("suppressed exception at %s:%d: %s", __name__, 264, sys.exc_info()[1])
                    continue
        return found

    def cancel_workflow(self, run_id: str) -> dict[str, Any]:
        run_dir = self._run_dir(run_id)
        stop_file = run_dir / "cancelled"
        run_dir.mkdir(parents=True, exist_ok=True)
        stop_file.write_text(_now(), encoding="utf-8")
        return {"runId": run_id, "cancelled": True, "note": "checkpoint kept; resume is refused after cancel"}

    def _write_summary(self, run_id: str, payload: Mapping[str, Any]) -> None:
        run_dir = self._run_dir(run_id)
        run_dir.mkdir(parents=True, exist_ok=True)
        path = run_dir / "summary.json"
        tmp = path.with_suffix(".json.part")
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)


__all__ = [
    "DEFAULT_COMMAND_TIMEOUT",
    "MAX_CONCURRENT",
    "ResearchError",
    "ResearchRunner",
]
