"""TaskSupervisor package: task identity, event sequencing and lifecycle control."""

from runtime.supervisor.state import (
    ALLOWED,
    TERMINAL_STATES,
    IllegalTransition,
    TaskState,
    ensure_transition,
)
from runtime.supervisor.supervisor import (
    EventRecorder,
    Task,
    TaskSupervisor,
    kill_descendants,
)

__all__ = [
    "ALLOWED",
    "TERMINAL_STATES",
    "IllegalTransition",
    "TaskState",
    "ensure_transition",
    "EventRecorder",
    "Task",
    "TaskSupervisor",
    "kill_descendants",
]
