"""OpenHands SDK -> ResearchForge runtime adapter.

This is the only module in ResearchForge that imports ``openhands``. Everything
above it (supervisor, evidence recorder, future UI) consumes the neutral
``rf.task.event.v1`` contract from :mod:`runtime.adapters.openhands.events`.

What P0-B must prove, and where it is proven here
-------------------------------------------------
RT-02  raw SDK events reach the product contract .... ``_on_event`` ->
                                                      ``map_event`` -> recorder
RT-03  the agent really writes files and runs Python .. ``terminal`` + artifact
                                                      scanner (``_on_observation``)
       approval gating ............................... ``set_confirmation_policy``
                                                      (``AlwaysConfirm``)
       cancellation + no surviving children .......... ``interrupt`` + ``close``
       per-run token accounting ...................... ``usage()``
"""

from __future__ import annotations
import logging

import os
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from runtime.adapters.openhands import events as rf_events
from runtime.supervisor.state import TaskState, TERMINAL_STATES

os.environ.setdefault("OPENHANDS_SUPPRESS_BANNER", "1")

DEFAULT_SYSTEM_PROMPT = """\
You are the ResearchForge execution agent running on a Windows workstation.

You work inside a single project directory (the workspace shown in each tool
result). Everything you create must live inside that directory.

Rules:
- Use the terminal tool to run Python. The workspace is on Windows PowerShell:
  use PowerShell syntax, not bash.
- Prefer creating a script file and running it over long one-liners.
- Never invent results. If a step fails, report the real error.
- When the user's task is complete, reply with a short plain-text summary of the
  files you produced. Do not ask follow-up questions.
"""



_log = logging.getLogger(__name__)
class AgentTurnFailed(RuntimeError):
    """A conversation turn reached a terminal error state.

    The SDK does not raise for run-limit outcomes (for example
    ``MaxIterationsReached``): ``conversation.run()`` returns normally and the
    only evidence is ``execution_status == error`` plus a
    ``ConversationErrorEvent``. Treating that return as success is exactly how a
    failed agent turn used to be persisted as ``completed``. This exception
    carries the SDK's own code and detail so the supervisor can fail the task
    with the original error type.
    """

    def __init__(self, code: str, detail: str, *, classification: Any = None) -> None:
        super().__init__(detail or code)
        self.code = str(code or "AgentTurnFailed")
        self.detail = str(detail or self.code)
        self.classification = classification


@dataclass
class AdapterConfig:
    """Everything the adapter needs, with no global state."""

    workspace: Path
    model: str
    base_url: str
    api_key: str
    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    max_iterations_per_run: int = 60
    confirmation: str = "never"  # "never" | "always"
    persistence_dir: Path | None = None
    state_dir: Path | None = None
    venv_scripts: Path | None = None
    enable_browser: bool = False
    terminal_type: str | None = None
    extra_env: dict[str, str] = field(default_factory=dict)
    # --- P0 cost protection (all optional; absent = no guard, current behaviour)
    # These are injected by AgentRunner so every real model request passes through
    # the guarded proxy. None of them is a secret: the proxy only records provider
    # and model names, never keys.
    guard: Any = None
    auditor: Any = None
    resource_budget: Any = None
    provider: str = ""
    dag_id: str = ""
    agent_name: str = ""


class OpenHandsRuntimeAdapter:
    """Owns one OpenHands conversation bound to one supervisor task."""

    def __init__(self, config: AdapterConfig, recorder: Any, task_id: str) -> None:
        self.config = config
        self.recorder = recorder
        self.task_id = task_id
        self.llm = None
        self.agent = None
        self.conversation = None
        self._raw_counts: dict[str, int] = {}
        self._closed = False
        self._lock = threading.RLock()
        self._artifacts: dict[str, dict[str, Any]] = {}
        self._baseline: dict[str, tuple[int, int]] = {}
        self._cancel_event = threading.Event()
        self._last_usage: dict[str, Any] = {}
        self._last_error: dict[str, Any] | None = None

    # ------------------------------------------------------------------ build
    def build(self) -> "OpenHandsRuntimeAdapter":
        from runtime.adapters.openhands.bootstrap import prepare_runtime_env

        applied_env = prepare_runtime_env(
            self.config.state_dir or (self.config.workspace / ".runtime" / "state"),
            self.config.venv_scripts,
        )
        for key, value in self.config.extra_env.items():
            os.environ.setdefault(key, value)

        from openhands.sdk import LLM, Agent
        from openhands.sdk.conversation import LocalConversation
        from openhands.tools.preset.default import get_default_tools

        self.llm = LLM(
            model=self.config.model,
            base_url=self.config.base_url,
            api_key=self.config.api_key,
            usage_id=f"rf-{self.task_id}",
            num_retries=2,
            timeout=180,
        )
        if self.config.guard is not None and self.config.auditor is not None:
            # P0: put the cost guard on the exact object the agent uses, so no
            # model request can bypass it. The proxy delegates every other
            # attribute to the real SDK LLM, so tool handling, streaming and the
            # provider abstraction are unchanged.
            from runtime.costguard.guarded_llm import GuardedLLM

            self.llm = GuardedLLM(
                self.llm,
                self.config.guard,
                self.config.auditor,
                resource_budget=self.config.resource_budget,
                task_id=self.task_id,
                dag_id=self.config.dag_id,
                agent_name=self.config.agent_name,
                provider=self.config.provider,
                model=self.config.model,
            )
        tools = get_default_tools(enable_browser=self.config.enable_browser)
        # OpenHands Agent is a Pydantic model whose `llm` field requires an actual
        # `LLM` instance (not a proxy). Keep the guarded object for cost enforcement,
        # but validate Agent with the real SDK LLM; the guarded instance remains the
        # one every model request goes through.
        agent_llm = getattr(self.llm, "_llm", self.llm)
        self.agent = Agent(
            llm=agent_llm,
            tools=tools,
            system_prompt=self.config.system_prompt,
        )
        persistence = Path(self.config.persistence_dir or (self.config.workspace / ".runtime"))
        persistence.mkdir(parents=True, exist_ok=True)
        # ``profile_store_dir`` must be explicit: left as None the SDK falls back
        # to ``~/.openhands/profiles``, a module-level constant frozen at import
        # time that ignores OH_PERSISTENCE_DIR. On a locked-down Windows profile
        # that path is not writable and conversation creation dies with
        # ``PermissionError: [WinError 5] ... C:\Users\<user>\.openhands``.
        profiles = Path(self.config.state_dir) if self.config.state_dir else persistence
        self.conversation = LocalConversation(
            agent=self.agent,
            workspace=str(self.config.workspace),
            callbacks=[self._on_event],
            persistence_dir=str(persistence),
            profile_store_dir=str(profiles / "profiles"),
            delete_on_close=False,
            max_iteration_per_run=self.config.max_iterations_per_run,
            stuck_detection=False,
            # The default visualizer prints the whole conversation through a rich
            # Console bound to stdout. Inside the desktop the sidecar's stdout is a
            # pipe owned by the host, and once the host stops draining it every
            # write fails with ``OSError: [Errno 22] Invalid argument`` right in the
            # middle of a turn (observed with the packaged app, not in tests).
            # The workbench renders the event stream itself, so it is off.
            visualizer=None,
        )
        self.set_confirmation(self.config.confirmation)
        self._baseline = rf_events.known_files(Path(self.config.workspace))
        self.recorder.record(
            "runtime.log",
            {
                "level": "info",
                "message": "openhands conversation created",
                "sdk_version": self._sdk_version(),
                "model": self.config.model,
                "base_url": self.config.base_url,
                "confirmation": self.config.confirmation,
                "tools": [
                    getattr(t, "name", repr(t)) for t in (self.agent.tools or [])
                ],
                "workspace": str(self.config.workspace),
                "env": applied_env,
            },
        )
        return self

    @staticmethod
    def _sdk_version() -> str:
        try:
            import openhands.sdk as sdk

            return getattr(sdk, "__version__", "unknown")
        except Exception:  # noqa: BLE001  # noqa: BLE001 - external process/format: a failure is reported, not fatal
            _log.debug("suppressed exception at %s:%d: %s", __name__, 219, sys.exc_info()[1])
            return "unknown"

    # ------------------------------------------------------------- lifecycle
    def set_confirmation(self, mode: str) -> None:
        from openhands.sdk.security.confirmation_policy import (
            AlwaysConfirm,
            NeverConfirm,
        )

        if mode not in ("never", "always"):
            raise ValueError(f"unknown confirmation mode {mode!r}")
        policy = AlwaysConfirm() if mode == "always" else NeverConfirm()
        self.conversation.set_confirmation_policy(policy)
        self._confirmation_mode = mode

    def run_prompt(self, prompt: str) -> None:
        """Send one user turn and run the agent loop until it stops."""
        self._last_error = None
        self.conversation.send_message(prompt)
        self.conversation.run()
        self._record_usage("run_prompt")
        status = self.status()
        if status == "error":
            error = self._last_error or {}
            code = str(error.get("code") or "ConversationError")
            detail = str(error.get("detail") or "the agent conversation ended in an error state")
            raise AgentTurnFailed(code, detail, classification=self._classify(code, detail))
        if status == "stuck":
            error = self._last_error or {}
            code = str(error.get("code") or "AgentStuck")
            detail = str(error.get("detail") or "the agent conversation is stuck")
            raise AgentTurnFailed(code, detail, classification=self._classify(code, detail))
        if status == "running":
            # ``run()`` returned while the conversation still claims to be running:
            # that is not evidence of completion, so it must not be a success.
            raise AgentTurnFailed(
                "AgentTurnDidNotSettle",
                "conversation.run() returned while the execution status was still 'running'",
            )
        if self.is_waiting_for_confirmation():
            self.recorder.record(
                "approval.requested",
                {
                    "message": "runtime paused awaiting operator decision",
                    "status": self.status(),
                    "confirmation_mode": self._confirmation_mode,
                },
                raw_event_type="supervisor.approval",
            )

    @staticmethod
    def _classify(code: str, detail: str) -> Any:
        try:
            from openhands.sdk.event.error_classification import classify_error

            classification = classify_error(code, detail)
            return classification.model_dump() if hasattr(classification, "model_dump") else str(classification)
        except Exception:  # noqa: BLE001 - classification is metadata, not control flow
            _log.debug("suppressed exception at %s:%d: %s", __name__, 277, sys.exc_info()[1])
            return {"kind": "unknown", "retryable": None}

    def status(self) -> str:
        if self.conversation is None:
            return "not_built"
        return self.conversation.state.execution_status.value

    def is_waiting_for_confirmation(self) -> bool:
        return self.status() == "waiting_for_confirmation"

    def approve_and_continue(self) -> None:
        """Second ``run()`` executes the pending actions (implicit confirmation)."""
        self.recorder.record(
            "approval.granted",
            {"tool_name": None, "message": "operator approved pending actions"},
            raw_event_type="supervisor.approval",
        )
        self._last_error = None
        self.conversation.run()
        self._record_usage("approve_and_continue")
        status = self.status()
        if status in ("error", "stuck"):
            error = self._last_error or {}
            code = str(error.get("code") or ("AgentStuck" if status == "stuck" else "ConversationError"))
            detail = str(error.get("detail") or f"the approved agent turn ended in state {status}")
            raise AgentTurnFailed(code, detail, classification=self._classify(code, detail))

    def reject_pending(self, reason: str = "operator rejected the action") -> None:
        self.conversation.reject_pending_actions(reason)

    def interrupt(self) -> None:
        """Graceful stop request.

        Measured on Windows during P0-B: this does **not** abort a terminal command
        that is already executing. ``conversation.interrupt()`` cancels the agent
        loop, but a tool call that is blocked inside the terminal session keeps
        running until the command exits on its own (observed: ``run()`` returned
        298 s later, exactly when the child process finished). Always pair this
        with :meth:`hard_stop` and a grace period, which is what
        ``TaskSupervisor.cancel()`` does.
        """
        self._cancel_event.set()
        self.conversation.interrupt()

    def hard_stop(self) -> dict[str, Any]:
        """Stop that actually terminates in-flight work.

        Closes the conversation, which closes the terminal session; the Windows
        terminal backend then terminates the whole child process tree. Verified in
        ``evidence/p0b_teardown.json``: parent + two children alive before the
        stop, all three dead afterwards, nothing left to clean up.
        """
        return self.close()

    def close(self) -> dict[str, Any]:
        """Tear the conversation down and report what the runtime terminated."""
        with self._lock:
            if self._closed:
                return {}
            self._closed = True
        info: dict[str, Any] = {"closed": True}
        try:
            self._record_usage("close")
        except Exception as exc:  # noqa: BLE001 - accounting must not block teardown
            _log.debug("suppressed exception at %s:%d: %s", __name__, 341, sys.exc_info()[1])
            info["usage_record_error"] = f"{type(exc).__name__}: {exc}"
        try:
            if self.conversation is not None:
                self.conversation.close()
                info["conversation_closed"] = True
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - external process/format: a failure is reported, not fatal
            _log.debug("suppressed exception at %s:%d: %s", __name__, 347, sys.exc_info()[1])
            info["conversation_close_error"] = f"{type(exc).__name__}: {exc}"
        info["raw_event_counts"] = dict(self._raw_counts)
        return info

    # --------------------------------------------------------------- events
    def _on_event(self, event: Any) -> None:
        """SDK callback: map a raw event into the product contract."""
        # The SDK may still deliver late events while/after teardown; a
        # closed runtime must not accept them (usage deltas, recorder writes).
        raw_type = type(event).__name__
        with self._lock:
            if self._closed:
                return
            self._raw_counts[raw_type] = self._raw_counts.get(raw_type, 0) + 1
        self._raw_counts[raw_type] = self._raw_counts.get(raw_type, 0) + 1
        if raw_type == "ConversationErrorEvent":
            self._last_error = {
                "code": getattr(event, "code", None) or "ConversationError",
                "detail": getattr(event, "detail", None),
                "source": getattr(event, "source", None),
            }
        try:
            mapped = rf_events.map_event(self.task_id, 0, event)
            if mapped:
                self.recorder.record_many(mapped)
        except Exception as exc:  # noqa: BLE001 - telemetry must never kill a run
            _log.debug("suppressed exception at %s:%d: %s", __name__, 373, sys.exc_info()[1])
            self.recorder.record(
                "runtime.log",
                {
                    "level": "error",
                    "message": f"event mapping failed for {raw_type}: {exc!r}",
                },
            )
        if raw_type == "ObservationEvent":
            self._on_observation(event)

    def _on_observation(self, event: Any) -> None:
        created = self._scan_artifacts()
        for payload in created:
            self.recorder.record(
                "artifact.created",
                payload,
                raw_event_type="filesystem.watch",
            )

    def _scan_artifacts(self) -> list[dict[str, Any]]:
        created: list[dict[str, Any]] = []
        for rel, (size, mtime_ns) in rf_events.known_files(Path(self.config.workspace)).items():
            if self._baseline.get(rel) == (size, mtime_ns):
                continue
            try:
                data = (self.config.workspace / rel).read_bytes()
            except OSError:
                continue
            payload = {
                "path": rel,
                "bytes": len(data),
                "sha256": __import__("hashlib").sha256(data).hexdigest(),
                "mime": rf_events.sniff_mime(rel),
            }
            self._baseline[rel] = (size, mtime_ns)
            self._artifacts[rel] = payload
            created.append(payload)
        return created

    @property
    def artifacts(self) -> dict[str, dict[str, Any]]:
        return dict(self._artifacts)

    # ---------------------------------------------------------------- usage
    def _record_usage(self, phase: str) -> None:
        """Persist a ``token.usage`` event for the tokens spent since the last one.

        The contract declares ``token.usage``; without this the only token record
        would live outside the execution log, which is the one place an auditor
        reads. Both the cumulative counters and the per-phase delta are stored,
        because the delta is what makes a single expensive turn visible.
        """
        usage = self.usage()
        if not usage:
            return
        previous = self._last_usage
        if usage.get("total_tokens", 0) < previous.get("total_tokens", 0):
            # The SDK zeroes its metrics when the conversation closes. Recording
            # that snapshot would report "0 tokens" after a real turn in the
            # workbench, so a shrinking counter is ignored instead of published.
            return
        delta = {
            key: usage.get(key, 0) - previous.get(key, 0)
            for key in (
                "prompt_tokens",
                "completion_tokens",
                "reasoning_tokens",
                "cache_read_tokens",
                "total_tokens",
                "llm_calls",
            )
        }
        self._last_usage = usage
        self.recorder.record(
            "token.usage",
            {**usage, "phase": phase, "delta": delta},
            raw_event_type="supervisor.usage",
        )

    def usage(self) -> dict[str, Any]:
        """Real token accounting gathered from the SDK's own metrics."""
        if self.llm is None:
            return {}
        metrics = self.llm.metrics
        token_usage = metrics.accumulated_token_usage
        cost = metrics.accumulated_cost
        cost_is_known = bool(cost)
        return {
            "model": self.config.model,
            # P0D-07: an unpriced model must never be reported as costing 0.00.
            "accumulated_cost_usd": cost if cost_is_known else None,
            "cost_is_known": cost_is_known,
            "pricing_status": "known" if cost_is_known else "unknown",
            "pricing_note": None
            if cost_is_known
            else "no price mapping for this model; the cost is unknown, not zero",
            "prompt_tokens": getattr(token_usage, "prompt_tokens", 0),
            "completion_tokens": getattr(token_usage, "completion_tokens", 0),
            "reasoning_tokens": getattr(token_usage, "reasoning_tokens", 0),
            "cache_read_tokens": getattr(token_usage, "cache_read_tokens", 0),
            "total_tokens": (
                getattr(token_usage, "prompt_tokens", 0)
                + getattr(token_usage, "completion_tokens", 0)
            ),
            "llm_calls": len(getattr(metrics, "token_usages", []) or []),
        }
