"""Runtime execution contract for ResearchForge.

Every real agent turn - from the Sidecar or from a DAG node - goes through
:class:`AgentRuntime`. Concrete runtimes (OpenHands, DSH/ACP) implement the
contract; ResearchForge keeps ownership of tasks, runs, events and checkpoints.

ResearchForge always remains the authoritative owner of task state. A runtime
returns a handle and reports progress, but it never writes task rows, event rows
or checkpoint rows directly.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol, runtime_checkable

DEFAULT_RUNTIME_NAME = "openhands"


@dataclass
class ExecutionContext:
    """Everything a runtime needs to execute one real agent turn."""

    project_id: str
    title: str
    prompt: str
    runtime_type: str
    workspace: str
    project_root: str
    # ``task_id`` / ``run_id`` are created by the runtime itself, so they may be
    # empty when the context is built. A runtime must return the real ids it
    # created in its :class:`TaskHandle` and never echo back a fabricated one.
    task_id: str = ""
    run_id: str = ""
    attempt: int = 1
    approval_mode: str = "auto"
    max_iterations: int = 8
    timeout_seconds: float = 900.0
    expected_output_files: list[str] = field(default_factory=list)
    enforce_write_scope: bool = False
    dag_id: str = ""
    agent_name: str = ""
    resume_context: dict[str, Any] | None = None
    resume_existing: bool = False

    def to_start_kwargs(self) -> dict[str, Any]:
        """Keyword arguments for the underlying ``AgentRunner.start`` call."""
        return {
            "project_id": self.project_id,
            "title": self.title,
            "prompt": self.prompt,
            "approval_mode": self.approval_mode,
            "max_iterations": self.max_iterations,
            "timeout_seconds": self.timeout_seconds,
            "expected_output_files": list(self.expected_output_files),
            "workspace_dir": self.workspace or None,
            "enforce_write_scope": self.enforce_write_scope,
            "dag_id": self.dag_id,
            "agent_name": self.agent_name,
        }


@dataclass
class TaskHandle:
    """What a runtime returns once a turn is accepted."""

    task_id: str
    run_id: str
    runtime_type: str
    runtime_session_id: str
    checkpoint_id: str = ""
    accepted: bool = True
    workspace: str = ""
    approval_mode: str = "auto"
    expected_output_files: list[str] = field(default_factory=list)
    attempt: int = 1


@dataclass
class RuntimeStatus:
    task_id: str
    run_id: str
    state: str
    runtime_session_id: str = ""
    checkpoint_id: str = ""
    detail: str = ""


@dataclass
class RuntimeEvent:
    seq: int
    type: str
    payload: dict[str, Any]
    created_at: float


@dataclass
class TaskResult:
    task_id: str
    run_id: str
    state: str
    outputs: dict[str, Any] = field(default_factory=dict)
    artifacts: list[str] = field(default_factory=list)
    detail: str = ""


@dataclass
class RuntimeHealth:
    runtime_type: str
    available: bool
    detail: str = ""
    latency_ms: float = 0.0


@runtime_checkable
class AgentRuntime(Protocol):
    """The unified production execution contract."""

    def start(self, context: ExecutionContext) -> TaskHandle: ...

    def resume(self, task_id: str, *, resume_context: dict[str, Any] | None = None) -> TaskHandle: ...

    def cancel(self, run_id: str, *, reason: str = "") -> RuntimeStatus: ...

    def status(self, run_id: str) -> RuntimeStatus: ...

    def events(self, task_id: str, *, after_seq: int = 0, limit: int = 200) -> list[RuntimeEvent]: ...

    def checkpoint(self, task_id: str) -> dict[str, Any]: ...

    def health(self) -> RuntimeHealth: ...

    def approve(self, run_id: str, *, note: str = "") -> RuntimeStatus: ...

    def deny(self, run_id: str, *, note: str = "") -> RuntimeStatus: ...

    def shutdown(self, *, reason: str = "") -> None: ...


class RuntimeError_(RuntimeError):
    """Raised when a runtime cannot honour a request."""


class RuntimeRegistry:
    """Selects a runtime adapter by name, with an audited safe default.

    Business code never names a concrete adapter. Initialization failure is
    reported honestly: the selected runtime is either built, or the call fails
    loudly - a runtime failure never silently becomes a "successful" no-op.
    """

    def __init__(self, default: str = DEFAULT_RUNTIME_NAME) -> None:
        self._default = default
        self._lock = threading.Lock()
        self._factories: dict[str, Callable[..., Any]] = {}
        self.selections: list[dict[str, Any]] = []

    def register(self, name: str, factory: Callable[..., Any]) -> None:
        with self._lock:
            self._factories[name] = factory

    @property
    def default(self) -> str:
        return self._default

    def names(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._factories)

    def select(self, name: str | None = None) -> str:
        requested = name or self._default
        with self._lock:
            known = tuple(self._factories)
        if requested not in self._factories:
            raise RuntimeError_(f"runtime {requested!r} is not registered; known: {list(known)}")
        return requested

    def create(self, name: str | None = None, **kwargs: Any) -> AgentRuntime:
        selected = self.select(name)
        factory = self._factories[selected]
        adapter = factory(**kwargs)
        self._audit(selected, requested=name)
        return adapter

    def _audit(self, selected: str, *, requested: str | None) -> None:
        with self._lock:
            self.selections.append(
                {
                    "requested": requested or self._default,
                    "selected": selected,
                    "at": time.time(),
                }
            )


__all__ = [
    "AgentRuntime",
    "ExecutionContext",
    "RuntimeError_",
    "RuntimeEvent",
    "RuntimeHealth",
    "RuntimeRegistry",
    "RuntimeStatus",
    "TaskHandle",
    "TaskResult",
]
