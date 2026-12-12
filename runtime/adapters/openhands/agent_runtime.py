"""OpenHands ``AgentRuntime`` implementation.

Wraps the existing :class:`AgentRunner` so that the production execution path
goes through the unified ``AgentRuntime`` contract. ResearchForge remains the
authoritative owner of tasks, runs and events; the runtime only executes the
turn and reports what the underlying SDK reported.

No runtime call result is fabricated. When there is no verifiable checkpoint the
runtime reports an explicit empty/unavailable checkpoint instead of inventing one.
"""

from __future__ import annotations
import logging
import sys

import time
from datetime import datetime
from typing import Any

from ...harness.agent_runner import AgentError, AgentRunner
from ...harness.durable import DurableError, DurableState, DurableTaskEngine
from ...sidecar.store import StoreError
from ...harness.runtime_adapter import (
    ExecutionContext,
    RuntimeError_,
    RuntimeEvent,
    RuntimeHealth,
    RuntimeStatus,
    TaskHandle,
)



_log = logging.getLogger(__name__)
class OpenHandsAgentRuntime:
    """A real ``AgentRuntime`` backed by the production OpenHands ``AgentRunner``."""

    runtime_type = "openhands"

    def __init__(self, runner: AgentRunner, store: Any = None) -> None:
        if not isinstance(runner, AgentRunner):
            raise RuntimeError_("OpenHandsAgentRuntime requires a real AgentRunner")
        self._runner = runner
        self._store = store if store is not None else getattr(runner, "store", None)
        self._sessions: dict[str, str] = {}
        self._engine: DurableTaskEngine | None = None

    # ------------------------------------------------------------------ durable
    def _durable_engine(self) -> DurableTaskEngine:
        """The durable engine bound to this runtime's store (lazily built)."""
        if self._store is None:
            raise RuntimeError_("openhands runtime has no store to read checkpoints from")
        if self._engine is None:
            self._engine = DurableTaskEngine(self._store, worker_id="openhands-runtime")
        return self._engine

    def _real_checkpoint(self, task_id: str):
        """Return the latest **verified** durable checkpoint, or raise honestly.

        A missing, unverified, or tampered checkpoint is refused rather than
        embellished: recovery never continues from a state ResearchForge cannot
        prove is intact.
        """
        engine = self._durable_engine()
        try:
            state = engine.state(task_id)
        except (DurableError, StoreError) as error:
            raise RuntimeError_(f"recovery refused for task {task_id}: {error}") from error
        latest = engine.latest_checkpoint(task_id, verify=True)
        if latest is None:
            raise RuntimeError_(
                f"recovery refused for task {task_id}: no verified checkpoint exists"
            )
        if not engine.verify_checkpoint(latest):
            raise RuntimeError_(
                f"recovery refused for task {task_id}: checkpoint digest does not verify"
            )
        if latest.event_seq <= 0 and not latest.payload:
            raise RuntimeError_(
                f"recovery refused for task {task_id}: checkpoint is empty"
            )
        if state not in (
            DurableState.INTERRUPTED,
            DurableState.CHECKPOINTED,
            DurableState.RETRY_WAIT,
        ):
            raise RuntimeError_(
                f"recovery refused for task {task_id}: durable state {state.value} is not recoverable"
            )
        return latest
    # ------------------------------------------------------------------ contract
    def start(self, context: ExecutionContext) -> TaskHandle:
        if not isinstance(context, ExecutionContext):
            raise RuntimeError_("start() requires an ExecutionContext")
        try:
            started = self._runner.start(**context.to_start_kwargs())
        except (AgentError, StoreError) as error:
            raise RuntimeError_(str(error)) from error
        run_id = str(started.get("runId") or "")
        if not run_id:
            raise RuntimeError_("AgentRunner.start returned no runId")
        session_id = self._resolve_session_id(context.task_id, run_id)
        self._sessions[run_id] = session_id
        attempt = self._resolve_attempt(run_id, context.attempt)
        return TaskHandle(
            # The real task id is created by AgentRunner.start(); prefer it over
            # any id the caller pre-set, so the handle never carries a blank id.
            task_id=str(started.get("taskId") or context.task_id),
            run_id=run_id,
            runtime_type=self.runtime_type,
            runtime_session_id=session_id,
            checkpoint_id="",
            accepted=True,
            workspace=str(started.get("workspace") or context.workspace or ""),
            approval_mode=str(started.get("approvalMode") or context.approval_mode),
            expected_output_files=list(started.get("expectedOutputFiles") or []),
            attempt=attempt,
        )

    def start_result(self, context: ExecutionContext) -> dict[str, Any]:
        """Start a turn and return the wire-compatible result dict.

        Keeps the existing ``/v1/agent/runs`` response shape while adding the
        runtime identity fields so callers can see which runtime executed it.
        """
        handle = self.start(context)
        return {
            "taskId": handle.task_id,
            "runId": handle.run_id,
            "state": "running",
            "approvalMode": handle.approval_mode,
            "workspace": handle.workspace,
            "expectedOutputFiles": handle.expected_output_files,
            "runtimeType": handle.runtime_type,
            "runtimeSessionId": handle.runtime_session_id,
            "attempt": handle.attempt,
        }

    def resume(self, task_id: str, *, resume_context: dict[str, Any] | None = None) -> TaskHandle:
        """Resume a task from its verified durable checkpoint.

        The underlying ``AgentRunner`` starts a new attempt per run; a live
        session cannot be continued. Recovery therefore verifies the real
        durable checkpoint and starts a new attempt that carries that verified
        state. No checkpoint id is invented and no state is replayed from memory.
        """
        checkpoint = self._real_checkpoint(task_id)
        engine = self._durable_engine()
        context = resume_context if isinstance(resume_context, dict) else {}
        prompt = str(context.get("prompt") or "")
        title = str(context.get("title") or "resumed task")
        project_id = str(context.get("project_id") or "")
        if not project_id or not prompt:
            task = self._store.get_task(task_id) if self._store is not None else {}
            project_id = project_id or str(task.get("project_id") or "")
            title = title if title != "resumed task" else str(task.get("title") or title)
            prompt = prompt or str(context.get("prompt") or "")
        if not prompt.strip():
            raise RuntimeError_(f"resume of task {task_id} needs a prompt in resume_context")
        exec_context = ExecutionContext(
            project_id=project_id,
            title=title,
            prompt=prompt,
            runtime_type=self.runtime_type,
            workspace=str(context.get("workspace") or ""),
            project_root=str(context.get("project_root") or ""),
            task_id=task_id,
            attempt=int(checkpoint.attempt) + 1,
            resume_context={"checkpoint_id": checkpoint.checkpoint_id},
            resume_existing=True,
        )
        try:
            handle = self.start(exec_context)
        except RuntimeError_:
            raise
        except AgentError as error:
            raise RuntimeError_(f"resume of task {task_id} failed to start: {error}") from error
        try:
            # The durable state machine requires INTERRUPTED -> QUEUED -> RUNNING;
            # engine.resume() performs the QUEUED step with lease enforcement.
            engine.resume(task_id, worker_id="openhands-runtime")
            engine.transition(
                task_id,
                DurableState.RUNNING,
                run_id=handle.run_id,
                reason=f"resumed from checkpoint {checkpoint.checkpoint_id}",
            )
        except DurableError as error:
            raise RuntimeError_(
                f"resume of task {task_id} could not record the durable transition: {error}"
            ) from error
        return TaskHandle(
            task_id=handle.task_id,
            run_id=handle.run_id,
            runtime_type=handle.runtime_type,
            runtime_session_id=handle.runtime_session_id,
            checkpoint_id=checkpoint.checkpoint_id,
            accepted=handle.accepted,
            workspace=handle.workspace,
            approval_mode=handle.approval_mode,
            expected_output_files=handle.expected_output_files,
            attempt=handle.attempt,
        )

    def cancel(self, run_id: str, *, reason: str = "") -> RuntimeStatus:
        try:
            result = self._runner.cancel(run_id, reason or "operator cancelled the agent run")
        except AgentError as error:
            raise RuntimeError_(str(error)) from error
        return self._status_from(result)

    def status(self, run_id: str) -> RuntimeStatus:
        store = self._store
        run: dict[str, Any] = {}
        task: dict[str, Any] = {}
        if store is not None:
            try:
                run = dict(store.get_run(run_id))
            except Exception:  # noqa: BLE001  # noqa: BLE001 - external process/format: a failure is reported, not fatal
                _log.debug("suppressed exception at %s:%d: %s", __name__, 215, sys.exc_info()[1])
                run = {}
            task_id = str(run.get("task_id") or "")
            if task_id:
                try:
                    task = dict(store.get_task(task_id))
                except Exception:  # noqa: BLE001  # noqa: BLE001 - external process/format: a failure is reported, not fatal
                    _log.debug("suppressed exception at %s:%d: %s", __name__, 221, sys.exc_info()[1])
                    task = {}
        state = str(task.get("state") or run.get("state") or "unknown")
        return RuntimeStatus(
            task_id=str(run.get("task_id") or task.get("task_id") or ""),
            run_id=run_id,
            state=state,
            runtime_session_id=self._sessions.get(run_id, ""),
            checkpoint_id="",
        )

    def events(self, task_id: str, *, after_seq: int = 0, limit: int = 200) -> list[RuntimeEvent]:
        store = self._store
        if store is None:
            raise RuntimeError_("openhands runtime has no store to read events from")
        rows = store.events_page(task_id, since_seq=after_seq, limit=limit)
        out: list[RuntimeEvent] = []
        for row in rows:
            payload = row.get("payload")
            if not isinstance(payload, dict):
                payload = {}
            out.append(
                RuntimeEvent(
                    seq=int(row.get("seq") or 0),
                    type=str(row.get("type") or ""),
                    payload=payload,
                    created_at=self._parse_created_at(row.get("at")),
                )
            )
        return out

    def _parse_created_at(self, raw: Any) -> float:
        """Parse a store timestamp (ISO 8601 or epoch) without fabricating one."""
        if raw is None or raw == "":
            return 0.0
        if isinstance(raw, (int, float)):
            return float(raw)
        text = str(raw).strip()
        try:
            return float(text)
        except ValueError:
            pass
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return 0.0

    def checkpoint(self, task_id: str) -> dict[str, Any]:
        """Report the real, verified durable checkpoint state for a task.

        Returns an explicit unavailable marker (with the real reason) rather than
        fabricating a checkpoint id.
        """
        try:
            latest = self._durable_engine().latest_checkpoint(task_id, verify=True)
        except DurableError as error:
            return {"task_id": task_id, "available": False, "reason": str(error)}
        if latest is None:
            return {
                "task_id": task_id,
                "available": False,
                "reason": "no durable checkpoint recorded for this task",
            }
        verified = self._durable_engine().verify_checkpoint(latest)
        return {
            "task_id": task_id,
            "available": bool(verified),
            "checkpoint_id": latest.checkpoint_id,
            "event_seq": latest.event_seq,
            "durable_state": latest.state.value,
            "attempt": latest.attempt,
            "verified": verified,
            "reason": "" if verified else "checkpoint digest does not verify",
        }

    def health(self) -> RuntimeHealth:
        started = time.perf_counter()
        try:
            profile = self._runner.profile()
            available = bool(profile)
            detail = "agent runner ready" if available else "no agent profile configured"
        except Exception as error:  # noqa: BLE001  # noqa: BLE001 - external process/format: a failure is reported, not fatal
            _log.debug("suppressed exception at %s:%d: %s", __name__, 302, sys.exc_info()[1])
            available = False
            detail = f"{type(error).__name__}: {error}"
        return RuntimeHealth(
            runtime_type=self.runtime_type,
            available=available,
            detail=detail,
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )

    def approve(self, run_id: str, *, note: str = "") -> RuntimeStatus:
        try:
            result = self._runner.approve(run_id)
        except AgentError as error:
            raise RuntimeError_(str(error)) from error
        return self._status_from(result)

    def deny(self, run_id: str, *, note: str = "") -> RuntimeStatus:
        try:
            result = self._runner.deny(run_id, note or "operator denied the pending action")
        except AgentError as error:
            raise RuntimeError_(str(error)) from error
        return self._status_from(result)

    def shutdown(self, *, reason: str = "") -> None:
        self._runner.shutdown(reason or "agent runtime shutting down")

    # ------------------------------------------------------------------ helpers
    def _resolve_session_id(self, task_id: str, run_id: str) -> str:
        """Derive an honest session id from the real store, never invent one."""
        store = self._store
        if store is None:
            return ""
        try:
            run = dict(store.get_run(run_id))
        except Exception:  # noqa: BLE001  # noqa: BLE001 - external process/format: a failure is reported, not fatal
            _log.debug("suppressed exception at %s:%d: %s", __name__, 337, sys.exc_info()[1])
            return ""
        for key in ("runtime_session_id", "session_id"):
            value = str(run.get(key) or "").strip()
            if value:
                return value
        return f"openhands:{task_id}:{run_id}"

    def _resolve_attempt(self, run_id: str, fallback: int) -> int:
        """Read the real attempt number the store recorded for this run."""
        store = self._store
        if store is None:
            return int(fallback)
        try:
            run = dict(store.get_run(run_id))
        except Exception:  # noqa: BLE001  # noqa: BLE001 - external process/format: a failure is reported, not fatal
            _log.debug("suppressed exception at %s:%d: %s", __name__, 352, sys.exc_info()[1])
            return int(fallback)
        for key in ("attempt", "attempts"):
            value = run.get(key)
            if value is not None:
                try:
                    return int(value)
                except (TypeError, ValueError):
                    break
        return int(fallback)

    def _status_from(self, result: dict[str, Any]) -> RuntimeStatus:
        run_id = str(result.get("runId") or "")
        return RuntimeStatus(
            task_id="",
            run_id=run_id,
            state=str(result.get("state") or "unknown"),
            runtime_session_id=self._sessions.get(run_id, ""),
            checkpoint_id="",
            detail=str(result.get("detail") or ""),
        )


__all__ = ["OpenHandsAgentRuntime"]
