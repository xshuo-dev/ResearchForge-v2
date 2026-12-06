"""Task lifecycle state machine for the ResearchForge supervisor.

The supervisor owns the task identity, the event sequence and the lifecycle
transitions. It deliberately does *not* re-implement the agent loop: an agent
runtime (OpenHands today) executes steps, the supervisor records and controls.

States
------
PENDING           created, nothing running
RUNNING           agent runtime is executing
WAITING_APPROVAL  agent proposed a tool action that needs a human decision
PAUSED            execution suspended (interrupt acknowledged)
CANCELLED         stopped by the operator; runtime + process tree verified dead
FAILED_CANCELLATION
                  a stop was requested but processes survived; never shown as a
                  success, because the operator asked for the work to end
COMPLETED         finished successfully
FAILED            finished with an error
INTERRUPTED       the owning process died before the work finished; never success

Transitions (only these are legal)
----------------------------------
PENDING          -> RUNNING, CANCELLED, FAILED
RUNNING          -> WAITING_APPROVAL, PAUSED, COMPLETED, FAILED, CANCELLED
WAITING_APPROVAL -> RUNNING, CANCELLED, FAILED
PAUSED           -> RUNNING, CANCELLED, FAILED
terminal states  -> (none)

Anything else raises :class:`IllegalTransition`, which is what makes a
"pressed stop but the agent kept running" bug impossible to record as normal.
"""

from __future__ import annotations

from enum import Enum


class TaskState(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    PAUSED = "paused"
    CANCELLED = "cancelled"
    FAILED_CANCELLATION = "failed_cancellation"
    COMPLETED = "completed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


TERMINAL_STATES = frozenset(
    {
        TaskState.CANCELLED,
        TaskState.FAILED_CANCELLATION,
        TaskState.COMPLETED,
        TaskState.FAILED,
        TaskState.INTERRUPTED,
    }
)

ALLOWED: dict[TaskState, frozenset[TaskState]] = {
    TaskState.PENDING: frozenset(
        {TaskState.RUNNING, TaskState.CANCELLED, TaskState.FAILED,
         TaskState.FAILED_CANCELLATION}
    ),
    TaskState.RUNNING: frozenset(
        {
            TaskState.WAITING_APPROVAL,
            TaskState.PAUSED,
            TaskState.COMPLETED,
            TaskState.FAILED,
            TaskState.CANCELLED,
            TaskState.FAILED_CANCELLATION,
        }
    ),
    TaskState.WAITING_APPROVAL: frozenset(
        {TaskState.RUNNING, TaskState.CANCELLED, TaskState.FAILED,
         TaskState.FAILED_CANCELLATION}
    ),
    TaskState.PAUSED: frozenset(
        {TaskState.RUNNING, TaskState.CANCELLED, TaskState.FAILED,
         TaskState.FAILED_CANCELLATION}
    ),
    TaskState.CANCELLED: frozenset(),
    TaskState.FAILED_CANCELLATION: frozenset(),
    TaskState.COMPLETED: frozenset(),
    TaskState.FAILED: frozenset(),
    TaskState.INTERRUPTED: frozenset(),
}


class IllegalTransition(RuntimeError):
    """Raised when the supervisor is asked to make an invalid lifecycle change."""

    def __init__(self, task_id: str, src: TaskState, dst: TaskState) -> None:
        super().__init__(
            f"task {task_id}: illegal transition {src.value} -> {dst.value}"
        )
        self.task_id = task_id
        self.src = src
        self.dst = dst


def ensure_transition(task_id: str, src: TaskState, dst: TaskState) -> None:
    if dst not in ALLOWED[src]:
        raise IllegalTransition(task_id, src, dst)
