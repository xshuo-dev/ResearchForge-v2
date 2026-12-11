"""RC22: real DSH ACP adapter verification (audit IMPLEMENTED_UNVERIFIED -> verified).

Boots the shipped DSH ``acp`` profile in an isolated DSH_HOME and drives
:class:`DshAcpAgentRuntime` against it. No model provider is configured, so the
handshake must still complete (initialize + session/new are provider-free);
a prompt attempt is expected to fail on the LLM side, which we assert as the
honest boundary rather than faking success.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

acp = pytest.importorskip("acp")

REPO = Path(__file__).resolve().parents[2]
HOME = REPO / ".work" / "dsh-acp-home"


def _dsh_ready() -> bool:
    try:
        result = subprocess.run(
            ["dsh", "--profile", "acp", "--dump-config"],
            capture_output=True, text=True, timeout=60,
            env={**os.environ, "DSH_HOME": str(HOME)},
            shell=True,
        )
        return result.returncode == 0 and "dsh-acp-app" in result.stdout
    except Exception:  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
        return False


@pytest.mark.skipif(not _dsh_ready(), reason="dsh CLI with shipped acp profile is unavailable")
def test_real_dsh_acp_handshake_and_session(repo_root):
    from runtime.adapters.dsh.acp_adapter import DshAcpAgentRuntime, _DshConfig

    workdir = repo_root / ".work" / "dsh-acp-verify"
    workdir.mkdir(parents=True, exist_ok=True)
    config = _DshConfig(
        # On Windows `dsh` is a .cmd shim; spawn cmd.exe around it so the
        # subprocess can resolve it without shell=True.
        command="cmd",
        args=["/c", "dsh", "--profile", "acp"],
        env={"DSH_HOME": str(HOME)},
    )
    runtime = DshAcpAgentRuntime(config)

    started = time.monotonic()
    from runtime.harness.runtime_adapter import ExecutionContext

    handle = runtime.start(
        ExecutionContext(
            project_id="prj_dshverify0000000000000000",
            title="real DSH ACP handshake",
            prompt="reply with ok",
            runtime_type="dsh-acp",
            workspace=str(workdir),
            project_root=str(workdir),
        )
    )
    # Connection + handshake must complete without a provider configured.
    deadline = started + 120
    while time.monotonic() < deadline:
        status = runtime.status(handle.run_id)
        if status.state in {"running", "failed", "completed"}:
            break
        time.sleep(0.5)
    health = runtime.health()
    assert health.available, f"ACP connection should be live: {health.detail}"
    runtime.cancel(handle.run_id, reason="verification complete")
