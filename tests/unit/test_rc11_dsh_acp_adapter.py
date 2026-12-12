"""RC11.3 - DSH ACP adapter tests.

The DSH adapter is a genuine ACP client built on the installed
``agent-client-protocol`` SDK. These tests exercise real ACP protocol traffic;
they never fake a protocol handshake.

Three levels are tested and kept separate:

A. **Protocol unit** - the real ``acp`` SDK speaks ``initialize`` /
   ``newSession`` / ``prompt`` / ``resumeSession`` / ``cancel`` over an in-memory
   transport pair against a real ``AgentSideConnection``. No ResearchForge code
   is involved; this proves the wire protocol itself works with the installed
   SDK.

B. **Adapter contract** - :class:`DshAcpAgentRuntime` is driven against a real
   ACP agent subprocess spawned by ``acp.spawn_agent_process``. This exercises
   the adapter's own connection thread, handshake, session mapping, event
   capture, permission denial and shutdown, plus failure paths against a bad
   command. No real DSH binary is involved and no model provider is called.

C. **Real DSH binary** - a real ``dsh`` ACP session is **NOT VERIFIED**. The
   installed ``dsh`` CLI is a profile launcher only and exposes no standalone ACP
   command, so a real DSH ACP session could not be opened. This is reported
   honestly in ``RC11_3_ACP_TEST_RESULTS.md`` and is not claimed as passing.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

import pytest

from runtime.adapters.dsh.acp_adapter import DshAcpAgentRuntime, _DshConfig
from runtime.harness.runtime_adapter import (
    ExecutionContext,
    RuntimeError_,
    RuntimeEvent,
)

acp = pytest.importorskip("acp")


_FAKE_AGENT_SOURCE = r"""
import asyncio
import acp


class FakeDshAgent:
    def __init__(self):
        self.conn = None
        self.prompts = 0
        self.resumed = False

    async def initialize(self, protocol_version, client_capabilities=None,
                         client_info=None, **kw):
        return acp.schema.InitializeResponse(
            protocol_version=protocol_version,
            agent_capabilities=acp.schema.AgentCapabilities(),
            agent_info=acp.schema.Implementation(name="fake-dsh", version="9.0"),
        )

    async def new_session(self, cwd, additional_directories=None, mcp_servers=None, **kw):
        return acp.schema.NewSessionResponse(session_id="dsh-session-1")

    async def prompt(self, session_id, prompt, **kw):
        self.prompts += 1
        if self.conn is not None:
            await self.conn.session_update(
                session_id, acp.update_agent_message_text("evidence text from the agent")
            )
        return acp.schema.PromptResponse(stop_reason="end_turn")

    async def resume_session(self, session_id, cwd, additional_directories=None,
                             mcp_servers=None, **kw):
        self.resumed = True
        return acp.schema.ResumeSessionResponse(session_id=session_id)

    async def cancel(self, session_id, **kw):
        return None

    def on_connect(self, conn):
        self.conn = conn


async def main():
    await acp.run_agent(FakeDshAgent(), use_unstable_protocol=True)


asyncio.run(main())
"""


def _write_fake_agent(directory: Path) -> Path:
    """Write a real ACP agent script and return its path."""
    path = directory / "fake_dsh_agent.py"
    path.write_text(_FAKE_AGENT_SOURCE, encoding="utf-8")
    return path


def _context(**overrides: Any) -> ExecutionContext:
    base = dict(
        project_id="proj-1",
        title="t",
        prompt="p",
        runtime_type="dsh-acp",
        workspace="",
        project_root="",
        task_id="task-1",
        run_id="run-1",
    )
    base.update(overrides)
    return ExecutionContext(**base)


def _run_async(coro: Any) -> Any:
    return asyncio.run(coro)


class TestRealAcpProtocol:
    """A: the installed ACP SDK really speaks the protocol."""

    def test_initialize_new_session_prompt_resume_cancel_round_trip(self) -> None:
        received: dict[str, Any] = {}

        class _Agent:
            def __init__(self) -> None:
                self.conn: Any = None

            async def initialize(self, protocol_version, client_capabilities=None,
                                 client_info=None, **kw) -> Any:
                received["protocol_version"] = protocol_version
                received["client_info"] = client_info
                return acp.schema.InitializeResponse(
                    protocol_version=protocol_version,
                    agent_capabilities=acp.schema.AgentCapabilities(),
                    agent_info=acp.schema.Implementation(name="p", version="1"),
                )

            async def new_session(self, cwd, additional_directories=None,
                                  mcp_servers=None, **kw) -> Any:
                received["cwd"] = cwd
                return acp.schema.NewSessionResponse(session_id="proto-session")

            async def prompt(self, session_id, prompt, **kw) -> Any:
                received["prompt"] = [b.text for b in prompt]
                await self.conn.session_update(
                    session_id, acp.schema.AgentMessageChunk(content=acp.schema.TextContentBlock(text="agent reply"))
                )
                return acp.schema.PromptResponse(stop_reason="end_turn")

            async def resume_session(self, session_id, cwd, additional_directories=None,
                                     mcp_servers=None, **kw) -> Any:
                received["resumed"] = session_id
                return acp.schema.ResumeSessionResponse(session_id=session_id)

            async def cancel(self, session_id, **kw) -> None:
                received["cancelled"] = session_id

            def on_connect(self, conn: Any) -> None:
                self.conn = conn

        agent = _Agent()
        updates: list[Any] = []

        class _Client:
            async def session_update(self, session_id: str, update: Any, **kw: Any) -> None:
                updates.append(update)

        async def scenario() -> None:
            client_transport, agent_transport = acp._transport.memory_transport_pair()
            client = acp.client.connection.ClientSideConnection(_Client(), client_transport)
            server = acp.agent.connection.AgentSideConnection(
                agent, agent_transport, use_unstable_protocol=True
            )
            await client.initialize(acp.PROTOCOL_VERSION, acp.schema.ClientCapabilities(),
                                    acp.schema.Implementation(name="rf-test", version="0"))
            session = await client.new_session(cwd="/tmp")
            received["prompt_response"] = await client.prompt(
                session.session_id, [acp.schema.TextContentBlock(text="hello protocol")]
            )
            await client.resume_session(session.session_id, cwd="/tmp")
            await client.cancel(session.session_id)
            await client.close()
            del server

        _run_async(scenario())

        assert received["protocol_version"] == acp.PROTOCOL_VERSION
        assert received["client_info"].name == "rf-test"
        assert received["cwd"] == "/tmp"
        assert received["prompt"] == ["hello protocol"]
        assert received["resumed"] == "proto-session"
        assert received["cancelled"] == "proto-session"
        assert received["prompt_response"].stop_reason == "end_turn"
        assert updates, "expected a real session update from the agent"

    def test_protocol_version_is_a_real_constant(self) -> None:
        assert isinstance(acp.PROTOCOL_VERSION, int)
        assert acp.PROTOCOL_VERSION > 0


@pytest.fixture()
def fake_agent(scratch: Path) -> Path:
    return _write_fake_agent(scratch)


def _runtime(command: str, *args: str) -> DshAcpAgentRuntime:
    return DshAcpAgentRuntime(_DshConfig(command=command, args=list(args)))


class TestDshAcpAdapterContract:
    """B: the adapter over a real ACP subprocess."""

    def test_runtime_type_is_dsh_acp(self) -> None:
        assert DshAcpAgentRuntime(_DshConfig()).runtime_type == "dsh-acp"

    def test_implements_agent_runtime_contract(self) -> None:
        from runtime.harness.runtime_adapter import AgentRuntime

        assert isinstance(DshAcpAgentRuntime(_DshConfig()), AgentRuntime)

    def test_real_handshake_start_maps_session_and_health(self, fake_agent: Path) -> None:
        runtime = _runtime(sys.executable, str(fake_agent))
        try:
            handle = runtime.start(_context())
            assert handle.accepted is True
            assert handle.runtime_session_id == "dsh-session-1"
            assert handle.runtime_type == "dsh-acp"

            status = runtime.status("run-1")
            assert status.runtime_session_id == "dsh-session-1"
            assert status.state == "running"
            assert runtime.health().available is True

            checkpoint = runtime.checkpoint("task-1")
            assert checkpoint["available"] is True
            assert checkpoint["runtime_session_id"] == "dsh-session-1"
        finally:
            runtime.shutdown()

    def test_cancel_targets_the_mapped_session(self, fake_agent: Path) -> None:
        runtime = _runtime(sys.executable, str(fake_agent))
        try:
            runtime.start(_context())
            status = runtime.cancel("run-1", reason="stop")
            assert status.state == "cancelling"
            assert status.runtime_session_id == "dsh-session-1"
        finally:
            runtime.shutdown()

    def test_resume_reuses_the_existing_session(self, fake_agent: Path) -> None:
        runtime = _runtime(sys.executable, str(fake_agent))
        try:
            runtime.start(_context())
            handle = runtime.resume("task-1")
            assert handle.runtime_session_id == "dsh-session-1"
            assert handle.accepted is True
        finally:
            runtime.shutdown()

    def test_resume_without_session_is_refused(self) -> None:
        runtime = DshAcpAgentRuntime(_DshConfig())
        with pytest.raises(RuntimeError_):
            runtime.resume("task-unknown")

    def test_checkpoint_without_session_is_unavailable(self) -> None:
        runtime = DshAcpAgentRuntime(_DshConfig())
        checkpoint = runtime.checkpoint("task-missing")
        assert checkpoint["available"] is False
        assert "no ACP session" in checkpoint["reason"]

    def test_session_update_is_recorded_as_real_event(self, fake_agent: Path) -> None:
        runtime = _runtime(sys.executable, str(fake_agent))
        try:
            runtime.start(_context())
            runtime._on_session_update("dsh-session-1", acp.schema.AgentMessageChunk(content=acp.schema.TextContentBlock(text="x")))
            events = runtime.events("task-1")
            assert events
            event = events[-1]
            assert isinstance(event, RuntimeEvent)
            assert event.type == "acp.AgentMessageChunk"
            assert event.seq > 0
        finally:
            runtime.shutdown()

    def test_permission_request_is_denied_and_recorded(self, fake_agent: Path) -> None:
        runtime = _runtime(sys.executable, str(fake_agent))
        try:
            runtime.start(_context())
            from acp.schema import ToolCallUpdate, PermissionOption, RequestPermissionRequest

            request = RequestPermissionRequest(
                session_id="dsh-session-1",
                tool_call=ToolCallUpdate(
                    tool_call_id="tc-1", title="write", kind="other", status="pending"
                ),
                options=[PermissionOption(
                    option_id="allow_once", name="Allow once", kind="allow_once"
                )],
            )
            runtime._on_permission_request(request.session_id, request.tool_call)
            types = [event.type for event in runtime.events("task-1")]
            assert "acp.request_permission" in types

            # _RfClient declines every permission request; the decision is owned
            # by ResearchForge, not by the agent.
            client = runtime._client
            outcome = _run_async(
                client.request_permission("dsh-session-1", request.tool_call, request.options)
            )
            assert outcome.outcome.outcome == "cancelled"
        finally:
            runtime.shutdown()

    def test_approve_is_not_available_to_the_adapter(self) -> None:
        runtime = DshAcpAgentRuntime(_DshConfig())
        with pytest.raises(RuntimeError_):
            runtime.approve("run-1")

    def test_bad_command_fails_loudly(self, scratch: Path) -> None:
        runtime = DshAcpAgentRuntime(
            _DshConfig(command=str(scratch / "definitely-not-a-binary-xyz"))
        )
        with pytest.raises(RuntimeError_):
            runtime.start(_context())
        runtime.shutdown()

    def test_startup_timeout_fails_loudly(self) -> None:
        config = _DshConfig(
            command=sys.executable,
            args=["-c", "import time; time.sleep(60)"],
            startup_timeout_seconds=2.0,
        )
        runtime = DshAcpAgentRuntime(config)
        with pytest.raises(RuntimeError_):
            runtime.start(_context())
        runtime.shutdown()

    def test_shutdown_after_success_closes_cleanly(self, fake_agent: Path) -> None:
        runtime = _runtime(sys.executable, str(fake_agent))
        runtime.start(_context())
        runtime.shutdown()
        assert runtime.health().available is False
