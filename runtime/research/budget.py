"""Resource accounting for P4-12: concurrent tasks, wall clock and token ceilings.

The budget is a hard gate, not a dashboard: when a limit is reached the next
acquire raises, the caller is expected to stop the work and release what it holds.
Every number here is measured from real events (task start/stop times and provider
token receipts); nothing is estimated.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any

MINIMUM_FOR_TASK = 1


class BudgetError(RuntimeError):
    """Raised when a task cannot start or is stopped because a limit was hit."""


@dataclass(frozen=True)
class Limits:
    max_tasks: int = 2
    max_minutes: float = 30.0
    max_tokens: int = 200_000

    def describe(self) -> dict[str, Any]:
        return {"maxTasks": self.max_tasks, "maxMinutes": self.max_minutes, "maxTokens": self.max_tokens}


@dataclass
class _Slot:
    task_id: str
    started_at: float
    tokens: int = 0


@dataclass
class ResourceBudget:
    """Tracks live tasks and their spend against a fixed set of limits."""

    limits: Limits = field(default_factory=Limits)
    _slots: dict[str, _Slot] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _clock: Any = time.monotonic
    _stopped: list[dict[str, Any]] = field(default_factory=list)
    # Tokens charged through :meth:`charge_request` when a task does not hold a
    # slot (the guarded model-request path). Kept separate from the per-slot
    # accounting so a request-level charge is never silently dropped.
    _request_tokens: int = 0

    # -- lifecycle ---------------------------------------------------------
    def acquire(self, task_id: str) -> dict[str, Any]:
        with self._lock:
            self._expire_locked()
            if task_id in self._slots:
                raise BudgetError(f"{task_id} already holds a slot")
            if len(self._slots) >= self.limits.max_tasks:
                raise BudgetError(
                    f"no slot available: {len(self._slots)} of {self.limits.max_tasks} tasks are running"
                )
            if self.spent_tokens_locked() >= self.limits.max_tokens:
                raise BudgetError(f"token budget is spent ({self.limits.max_tokens})")
            self._slots[task_id] = _Slot(task_id=task_id, started_at=self._clock())
            return self._snapshot_locked()

    def release(self, task_id: str) -> dict[str, Any]:
        with self._lock:
            self._slots.pop(task_id, None)
            return self._snapshot_locked()

    def release_all(self, reason: str = "shutdown") -> list[str]:
        with self._lock:
            released = sorted(self._slots)
            self._slots.clear()
            if released:
                self._stopped.append({"at": time.time(), "reason": reason, "tasks": released})
            return released

    # -- accounting --------------------------------------------------------
    def charge(self, task_id: str, tokens: int) -> dict[str, Any]:
        """Record tokens for a live task; raises when that pushes the run over budget."""
        if tokens < 0:
            raise BudgetError("token charge cannot be negative")
        with self._lock:
            slot = self._slots.get(task_id)
            if slot is None:
                raise BudgetError(f"{task_id} is not running")
            slot.tokens += tokens
            spent = self.spent_tokens_locked()
            if spent > self.limits.max_tokens:
                raise BudgetError(
                    f"token budget exceeded: {spent} of {self.limits.max_tokens} tokens"
                )
            return self._snapshot_locked()

    def spent_tokens_locked(self) -> int:
        return sum(slot.tokens for slot in self._slots.values()) + self._request_tokens

    # -- request-path token ceiling (P0 cost protection) -------------------
    def would_exceed(self, tokens: int) -> bool:
        """Whether charging ``tokens`` more would break the shared token ceiling.

        This is the pre-call check the guarded model path uses, so a request that
        would push the run over the ceiling is refused *before* it reaches the
        provider. It is a process-wide ceiling: every agent and every DAG node
        shares it.
        """
        with self._lock:
            self._expire_locked()
            return self.spent_tokens_locked() + max(0, int(tokens)) > self.limits.max_tokens

    def charge_request(self, task_id: str, tokens: int) -> dict[str, Any]:
        """Record tokens for one model request against the shared token ceiling.

        Unlike :meth:`charge`, this does not require the task to hold a slot, so it
        is safe to call from the model-request boundary for any task. Raises
        :class:`BudgetError` when the ceiling would be broken.
        """
        if tokens < 0:
            raise BudgetError("token charge cannot be negative")
        with self._lock:
            self._expire_locked()
            spent = self.spent_tokens_locked()
            if spent + tokens > self.limits.max_tokens:
                raise BudgetError(
                    f"token budget exceeded: {spent + tokens} of {self.limits.max_tokens} tokens"
                )
            slot = self._slots.get(task_id)
            if slot is not None:
                slot.tokens += tokens
            else:
                self._request_tokens += tokens
            return self._snapshot_locked()

    def overdue(self) -> list[str]:
        with self._lock:
            self._expire_locked()
            return sorted(self._slots)

    def _expire_locked(self) -> None:
        limit = self.limits.max_minutes * 60.0
        now = self._clock()
        for task_id in list(self._slots):
            if now - self._slots[task_id].started_at > limit:
                self._stopped.append(
                    {"at": time.time(), "reason": "wall clock", "tasks": [task_id]}
                )
                del self._slots[task_id]

    # -- reporting ---------------------------------------------------------
    def _snapshot_locked(self) -> dict[str, Any]:
        """Caller already holds the lock (Lock is not reentrant, so this must not take it)."""
        now = self._clock()
        return {
                "limits": self.limits.describe(),
                "running": {
                    slot.task_id: {
                        "minutes": round((now - slot.started_at) / 60.0, 3),
                        "tokens": slot.tokens,
                    }
                    for slot in self._slots.values()
                },
            "tokensSpent": self.spent_tokens_locked(),
            "tokensRemaining": max(0, self.limits.max_tokens - self.spent_tokens_locked()),
            "stopped": list(self._stopped),
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            self._expire_locked()
            return self._snapshot_locked()


__all__ = ["BudgetError", "Limits", "MINIMUM_FOR_TASK", "ResourceBudget"]
