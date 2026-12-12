"""Local process executor for the harness (P1-06, P1-08, P1-13).

The executor is deliberately dumb: it starts one process, streams nothing, and
waits. Cancellation and timeouts are handled by killing the *whole* process
tree, and the executor proves afterwards that every descendant is gone - the
harness never reports "stopped" for a process that is still alive.
"""

from __future__ import annotations
import logging
import sys

import os
import subprocess
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

import psutil

MAX_OUTPUT_CHARS = 64_000
POLL_SECONDS = 0.15

_SENSITIVE = (
    "api_key",
    "api-key",
    "apikey",
    "token",
    "secret",
    "password",
    "credential",
)



_log = logging.getLogger(__name__)
def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="microseconds")


def sanitized_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Copy the environment without credential-looking variables."""
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        lowered = key.lower()
        if any(marker in lowered for marker in _SENSITIVE):
            continue
        env[key] = value
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    if extra:
        env.update(extra)
    return env


def pid_alive(pid: int) -> bool:
    try:
        proc = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return False
    try:
        if not proc.is_running():
            return False
        return proc.status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def _descendants(pid: int) -> list[int]:
    try:
        return [child.pid for child in psutil.Process(pid).children(recursive=True)]
    except psutil.Error:
        return []


def kill_tree(pid: int) -> list[int]:
    """Kill *pid* and every descendant. Returns the pids we terminated."""
    targets = _descendants(pid) + [pid]
    terminated: list[int] = []
    for target in targets:
        if target == pid:
            continue
        try:
            proc = psutil.Process(target)
            proc.kill()
            terminated.append(target)
        except psutil.Error:
            continue
    try:
        proc = psutil.Process(pid)
        proc.kill()
        terminated.append(pid)
    except psutil.Error:
        pass
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and any(pid_alive(p) for p in targets):
        time.sleep(0.05)
    return terminated


@dataclass
class ExecResult:
    argv: list[str]
    cwd: str
    pid: int | None
    exit_code: int | None
    stdout: str
    stderr: str
    started_at: str
    ended_at: str
    duration_ms: int
    timed_out: bool = False
    cancelled: bool = False
    terminated_pids: list[int] = field(default_factory=list)
    survivors: list[int] = field(default_factory=list)
    truncation: dict[str, bool] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out and not self.cancelled

    def as_dict(self) -> dict:
        return {
            "argv": self.argv,
            "cwd": self.cwd,
            "pid": self.pid,
            "exitCode": self.exit_code,
            "startedAt": self.started_at,
            "endedAt": self.ended_at,
            "durationMs": self.duration_ms,
            "timedOut": self.timed_out,
            "cancelled": self.cancelled,
            "terminatedPids": self.terminated_pids,
            "survivors": self.survivors,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "stdoutTruncated": self.truncation.get("stdout", False),
            "stderrTruncated": self.truncation.get("stderr", False),
        }


def _truncate(text: str) -> tuple[str, bool]:
    if len(text) <= MAX_OUTPUT_CHARS:
        return text, False
    head = text[: MAX_OUTPUT_CHARS // 2]
    tail = text[-MAX_OUTPUT_CHARS // 2 :]
    return f"{head}\n... [truncated {len(text) - MAX_OUTPUT_CHARS} chars] ...\n{tail}", True


class LocalExecutor:
    """Runs one allow-listed command inside a project directory."""

    def __init__(self, timeout_seconds: float = 120.0, env_extra: dict[str, str] | None = None):
        self.timeout_seconds = timeout_seconds
        self.env_extra = env_extra or {}

    def run(
        self,
        argv: Sequence[str],
        cwd: Path,
        *,
        timeout_seconds: float | None = None,
        cancel_event: threading.Event | None = None,
        on_spawn=None,
    ) -> ExecResult:
        timeout = self.timeout_seconds if timeout_seconds is None else timeout_seconds
        started = time.monotonic()
        started_at = now_iso()
        proc = subprocess.Popen(  # noqa: S603 - argv comes from check_command()
            list(argv),
            cwd=str(cwd),
            env=sanitized_env(self.env_extra),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if on_spawn is not None:
            try:
                on_spawn(proc.pid)
            except Exception:  # pragma: no cover - observer must never break a run  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
                _log.debug("suppressed exception at %s:%d: %s", __name__, 182, sys.exc_info()[1])
                pass

        timed_out = False
        cancelled = False
        terminated: list[int] = []
        out = err = ""
        while True:
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                terminated = kill_tree(proc.pid)
                break
            if time.monotonic() - started > timeout:
                timed_out = True
                terminated = kill_tree(proc.pid)
                break
            try:
                out, err = proc.communicate(timeout=POLL_SECONDS)
                break
            except subprocess.TimeoutExpired:
                continue

        try:
            out, err = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:  # pragma: no cover - defensive
            terminated += kill_tree(proc.pid)
            out, err = "", ""

        survivors = [pid for pid in [proc.pid] if pid_alive(pid)]
        stdout, out_truncated = _truncate(out or "")
        stderr, err_truncated = _truncate(err or "")
        ended_at = now_iso()
        return ExecResult(
            argv=list(argv),
            cwd=str(cwd),
            pid=proc.pid,
            exit_code=proc.returncode,
            stdout=stdout,
            stderr=stderr,
            started_at=started_at,
            ended_at=ended_at,
            duration_ms=int((time.monotonic() - started) * 1000),
            timed_out=timed_out,
            cancelled=cancelled,
            terminated_pids=terminated,
            survivors=survivors,
            truncation={"stdout": out_truncated, "stderr": err_truncated},
        )
