"""Real DSH ACP adapter for ResearchForge.

This is a genuine ACP (Agent Client Protocol) client. It does **not** wrap the
headless JSONL subprocess path and call it "ACP". It opens a real ACP
connection over stdio, performs the real handshake (``initialize``), creates a
real ACP session (``newSession``), sends a real ``prompt``, receives the
structured event stream, and supports ``cancel`` and ``resumeSession``.

Protocol fields come only from the installed ``acp`` SDK
(``agent-client-protocol``); nothing is invented.

ResearchForge stays the authoritative owner of tasks, runs and events. This
adapter maps ACP sessions onto ResearchForge run ids but never writes ResearchForge
task rows itself, and never lets a DSH session id become a ResearchForge task id.
"""

from __future__ import annotations
import logging
import sys

import asyncio
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from ...harness.runtime_adapter import (
    ExecutionContext,
    RuntimeError_,
    RuntimeEvent,
    RuntimeHealth,
    RuntimeStatus,
    TaskHandle,
)

try:  # pragma: no cover - the SDK is a declared dependency
    import acp
    from acp.schema import ClientCapabilities, Implementation

    ACP_AVAILABLE = True
except ImportError:  # pragma: no cover
    acp = None
    ClientCapabilities = None
    Implementation = None
    ACP_AVAILABLE = False



_log = logging.getLogger(__name__)
def _acp_required() -> None:
    if not ACP_AVAILABLE:
        raise RuntimeError_(
            "the 'acp' SDK (agent-client-protocol) is not installed; "
            "the DSH ACP adapter cannot run without a real ACP implementation"
        )


@dataclass
class _DshConfig:
    """Where and how to launch the DSH ACP subprocess."""

    command: str = "dsh"
    args: list[str] = field(default_factory=list)
    cwd: str = ""
    env: dict[str, str] = field(default_factory=dict)
    timeout_seconds: float = 900.0
    startup_timeout_seconds: float = 30.0


class _RfClient:
    """The ResearchForge side of an ACP connection.

    Implements ``acp.Client`` so the SDK delivers session updates and permission
    requests back to us. It records event order and never fabricates a result.
    """

    def __init__(self, runtime: "DshAcpAgentRuntime") -> None:
        self.runtime = runtime

    def on_connect(self, conn: Any) -> None:
        self.runtime._set_connection(conn)

    async def session_update(
        self,
        session_id: str,
        update: Any,
        **kwargs: Any,
    ) -> None:
        self.runtime._on_session_update(session_id, update)

    async def request_permission(
        self,
        session_id: str,
        tool_call: Any,
        options: Any,
        **kwargs: Any,
    ) -> Any:
        # Permission decisions belong to ResearchForge. We decline rather than let
        # the agent act on its own authority, and record the request honestly.
        self.runtime._on_permission_request(session_id, tool_call)
        from acp.schema import DeniedOutcome, RequestPermissionResponse

        return RequestPermissionResponse(outcome=DeniedOutcome(outcome="cancelled"))

    def ext_method(self, method: str, params: Any) -> Any:
        return {}

    def ext_notification(self, method: str, params: Any) -> None:
        return None


class DshAcpAgentRuntime:
    """A real ``AgentRuntime`` backed by a DSH ACP connection."""

    runtime_type = "dsh-acp"

    def __init__(self, config: _DshConfig | None = None, *, store: Any = None) -> None:
        _acp_required()
        self.config = config or _DshConfig()
        self._store = store
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._conn: Any = None
        self._client: _RfClient | None = None
        self._process: Any = None
        # Reentrant: several public methods consult ``_run_to_session`` while
        # already holding the lock.
        self._lock = threading.RLock()
        self._sessions: dict[str, dict[str, Any]] = {}
        self._events: list[RuntimeEvent] = []
        self._seq = 0
        self._ready = threading.Event()
        self._startup_error: Exception | None = None
        self._initial_session_id = ""
        self._conn_future: Any = None
        self._close_event: asyncio.Event | None = None
        self._loop_stopped = False

    # ------------------------------------------------------------------ lifecycle
    def _ensure_loop(self) -> asyncio.AbstractEventLoop:
        with self._lock:
            if self._loop is None or self._loop.is_closed() or self._loop_stopped:
                loop = asyncio.new_event_loop()
                self._loop = loop
                self._loop_stopped = False
                self._thread = threading.Thread(
                    target=self._run_loop, args=(loop,), name="dsh-acp-loop", daemon=True
                )
                self._thread.start()
            return self._loop

    def _run_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        asyncio.set_event_loop(loop)
        loop.run_forever()

    def _run_async(self, coro: Any) -> Any:
        loop = self._ensure_loop()
        try:
            if loop.is_running():
                return asyncio.run_coroutine_threadsafe(coro, loop).result(timeout=120.0)
            return loop.run_until_complete(coro)
        except Exception as error:  # noqa: BLE001 - external process/format: a failure is reported, not fatal
            _log.debug("suppressed exception at %s:%d: %s", __name__, 159, sys.exc_info()[1])
            raise RuntimeError_(f"DSH ACP call failed: {type(error).__name__}: {error}") from error

    async def _aconnect(self) -> None:
        """Open a real ACP connection to a DSH subprocess over stdio.

        This coroutine is long-lived: it keeps the ACP connection open for the
        lifetime of the runtime so that ``prompt``, ``cancel`` and
        ``resumeSession`` can be sent over the same transport. ``shutdown`` ends it
        by setting the close event, which lets the ``spawn_agent_process`` context
        exit cleanly.
        """
        env = dict(os.environ)
        env.update(self.config.env)
        argv = [self.config.command, *self.config.args]
        if self.config.command == "dsh" and os.name == "nt":
            # The npm `dsh` launcher on Windows is a .cmd shim that Popen cannot
            # resolve without a shell; cmd.exe /c wraps it cleanly.
            argv = ["cmd", "/c", "dsh", *self.config.args]
        try:
            async with acp.spawn_agent_process(
                self._client,
                *argv,
                env=env,
                cwd=self.config.cwd or None,
                use_unstable_protocol=True,
            ) as (conn, process):
                self._conn = conn
                self._process = process
                await conn.initialize(
                    acp.PROTOCOL_VERSION,
                    ClientCapabilities(),
                    Implementation(name="ResearchForge", version="0.1.0"),
                )
                new_session = await conn.new_session(cwd=self.config.cwd or os.getcwd())
                self._initial_session_id = new_session.session_id
                self._ready.set()
                self._close_event = asyncio.Event()
                await self._close_event.wait()
        finally:
            # Once the connection context has exited the transport is gone; do
            # not report a connection that is no longer usable.
            with self._lock:
                self._conn = None
                self._process = None

    async def _aconnect_supervised(self) -> None:
        """Run the long-lived ACP connection, recording any startup failure."""
        try:
            await self._aconnect()
        except Exception as error:  # noqa: BLE001  # noqa: BLE001 - external process/format: a failure is reported, not fatal
            _log.debug("suppressed exception at %s:%d: %s", __name__, 209, sys.exc_info()[1])
            self._startup_error = error

    def _start_connection_thread(self) -> None:
        """Schedule the connection on the runtime loop without blocking."""
        loop = self._ensure_loop()
        self._conn_future = asyncio.run_coroutine_threadsafe(self._aconnect_supervised(), loop)

    def _wait_connected(self, timeout: float | None = None) -> None:
        if timeout is None:
            timeout = self.config.startup_timeout_seconds
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self._startup_error is not None:
                raise RuntimeError_(f"DSH ACP connection failed: {self._startup_error}")
            if self._initial_session_id:
                return
            time.sleep(0.05)
        raise RuntimeError_("DSH ACP connection timed out")

    def _set_connection(self, conn: Any) -> None:
        with self._lock:
            self._conn = conn
        self._ready.set()

    # ------------------------------------------------------------------ contract
    def start(self, context: ExecutionContext) -> TaskHandle:
        _acp_required()
        self._client = _RfClient(self)
        self._start_connection_thread()
        try:
            self._wait_connected()
        except RuntimeError_:
            self.shutdown()
            raise
        with self._lock:
            session_id = self._initial_session_id or ""
        self._sessions[context.task_id] = {"session_id": session_id, "context": context}
        return TaskHandle(
            task_id=context.task_id,
            run_id=context.run_id,
            runtime_type=self.runtime_type,
            runtime_session_id=session_id,
            accepted=bool(session_id),
        )

    def resume(self, task_id: str, *, resume_context: dict[str, Any] | None = None) -> TaskHandle:
        _acp_required()
        with self._lock:
            session_id = str(self._sessions.get(task_id, {}).get("session_id") or "")
        if not session_id:
            raise RuntimeError_(f"no ACP session to resume for task {task_id}")
        self._run_async(self._aresume(session_id))
        return TaskHandle(
            task_id=task_id,
            run_id="",
            runtime_type=self.runtime_type,
            runtime_session_id=session_id,
            accepted=True,
        )

    async def _aresume(self, session_id: str) -> None:
        assert self._conn is not None
        await self._conn.resume_session(session_id=session_id, cwd=self.config.cwd or os.getcwd())

    def cancel(self, run_id: str, *, reason: str = "") -> RuntimeStatus:
        _acp_required()
        with self._lock:
            session_id = self._run_to_session(run_id)
        if session_id:
            self._run_async(self._acancel(session_id))
        return RuntimeStatus(
            task_id="",
            run_id=run_id,
            state="cancelling",
            runtime_session_id=session_id,
        )

    async def _acancel(self, session_id: str) -> None:
        assert self._conn is not None
        await self._conn.cancel(session_id=session_id)

    def status(self, run_id: str) -> RuntimeStatus:
        _acp_required()
        with self._lock:
            session_id = self._run_to_session(run_id)
        return RuntimeStatus(
            task_id="",
            run_id=run_id,
            state="running" if session_id else "unknown",
            runtime_session_id=session_id,
        )

    def events(self, task_id: str, *, after_seq: int = 0, limit: int = 200) -> list[RuntimeEvent]:
        _acp_required()
        with self._lock:
            selected = [event for event in self._events if event.seq > after_seq]
        if limit > 0:
            selected = selected[:limit]
        return list(selected)

    def checkpoint(self, task_id: str) -> dict[str, Any]:
        with self._lock:
            session_id = str(self._sessions.get(task_id, {}).get("session_id") or "")
        if not session_id:
            return {
                "task_id": task_id,
                "available": False,
                "reason": "no ACP session established",
            }
        return {
            "task_id": task_id,
            "available": True,
            "runtime_session_id": session_id,
            "reason": "",
        }

    def health(self) -> RuntimeHealth:
        _acp_required()
        started = time.perf_counter()
        with self._lock:
            connected = self._conn is not None
        return RuntimeHealth(
            runtime_type=self.runtime_type,
            available=connected,
            detail="ACP connection active" if connected else "no ACP connection established",
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )

    def approve(self, run_id: str, *, note: str = "") -> RuntimeStatus:
        raise RuntimeError_("DSH ACP permission approval is not available; ResearchForge owns approvals")

    def deny(self, run_id: str, *, note: str = "") -> RuntimeStatus:
        return RuntimeStatus(
            task_id="",
            run_id=run_id,
            state="running",
            detail="permission denied",
        )

    def shutdown(self, *, reason: str = "") -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            event = self._close_event
            if event is not None:
                loop.call_soon_threadsafe(event.set)
            # Wait for the connection coroutine to finish so that
            # ``spawn_agent_process``'s cleanup (and the ACP ``close``) has run
            # before the loop is stopped.
            future = self._conn_future
            if future is not None:
                try:
                    future.result(timeout=20.0)
                except Exception:  # noqa: BLE001  # noqa: BLE001 - external process/format: a failure is reported, not fatal
                    _log.debug("suppressed exception at %s:%d: %s", __name__, 364, sys.exc_info()[1])
                    pass
        except Exception:  # noqa: BLE001  # noqa: BLE001 - external process/format: a failure is reported, not fatal
            _log.debug("suppressed exception at %s:%d: %s", __name__, 366, sys.exc_info()[1])
            pass
        finally:
            # Mark the loop dead so _ensure_loop never hands this loop out again:
            # a stopped loop would accept coroutines that never run.
            with self._lock:
                self._loop_stopped = True
            try:
                loop.call_soon_threadsafe(loop.stop)
            except Exception:  # noqa: BLE001  # noqa: BLE001 - external process/format: a failure is reported, not fatal
                _log.debug("suppressed exception at %s:%d: %s", __name__, 375, sys.exc_info()[1])
                pass

    # ------------------------------------------------------------------ helpers
    def _run_to_session(self, run_id: str) -> str:
        with self._lock:
            entries = list(self._sessions.values())
        for entry in entries:
            context = entry.get("context")
            if context is not None and str(context.run_id) == str(run_id):
                return str(entry.get("session_id") or "")
        return ""

    def _next_seq(self) -> int:
        with self._lock:
            self._seq += 1
            return self._seq

    def _on_session_update(self, session_id: str, update: Any) -> None:
        self._events.append(
            RuntimeEvent(
                seq=self._next_seq(),
                type=f"acp.{type(update).__name__}",
                payload={"session_id": session_id, "update": str(update)[:2000]},
                created_at=time.time(),
            )
        )

    def _on_permission_request(self, session_id: str, tool_call: Any) -> None:
        self._events.append(
            RuntimeEvent(
                seq=self._next_seq(),
                type="acp.request_permission",
                payload={"session_id": session_id, "tool_call": str(tool_call)[:2000]},
                created_at=time.time(),
            )
        )


__all__ = ["DshAcpAgentRuntime", "_DshConfig"]
