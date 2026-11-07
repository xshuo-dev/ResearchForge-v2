"""P2-12: the HTTP transport and the OAuth client-credentials flow, end to end.

The authorization server and the MCP endpoint are real processes started by this test (see
``runtime/mcp/servers/loopback_http.py``); no third-party provider is contacted. What is
verified is the client behaviour: scope minimisation, the ``Mcp-Session-Id`` round trip, a
refused token, an insufficient scope, and the SSRF rule that keeps a shipped build away from
loopback endpoints unless the operator opts in.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from runtime.mcp.manager import McpConfigError, McpManager, ServerSpec
from runtime.security.secrets import SecretStore
from runtime.sidecar.store import Store

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture()
def loopback(scratch):
    import os

    env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen(
        [sys.executable, "-m", "runtime.mcp.servers.loopback_http", "--port", "0"],
        cwd=str(REPO),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        assert proc.stdout is not None
        line = proc.stdout.readline()
        assert line.strip(), f"the loopback server printed nothing; stderr={proc.stderr.read()[:400] if proc.stderr else ''}"
        ready = json.loads(line)
        ready["base"] = f"http://127.0.0.1:{ready['port']}"
        yield ready
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover
            proc.kill()


@pytest.fixture()
def manager(scratch):
    store = Store(scratch / "state")
    return McpManager(store=store, state_dir=scratch / "state", secrets=SecretStore(store))


def _http_spec(manager, ready) -> ServerSpec:
    manager.secrets.put(
        "mcp.loopback",
        "clientSecret",
        ready["clientSecret"],
    )
    spec = ServerSpec.from_config(
        {
            "id": "mcp.loopback",
            "name": "loopback http",
            "transport": "http",
            "url": f"{ready['base']}/mcp",
            "allowLoopback": True,
            "oauth": {
                "tokenUrl": f"{ready['base']}/token",
                "clientId": ready["clientId"],
                "scopes": ["mcp.read", "mcp.call"],
                "secretName": "clientSecret",
            },
        },
        cwd=REPO,
    )
    manager.save_spec(spec)
    return spec


def test_http_transport_handshake_tools_and_call(manager, loopback):
    _http_spec(manager, loopback)
    started = manager.start("mcp.loopback")
    assert started["running"] is True
    assert started["handshake"]["serverInfo"]["name"] == "loopback-http"
    assert started["handshake"]["protocolVersion"] == "2025-06-18"
    assert [tool["name"] for tool in started["tools"]] == ["echo"]
    # the server handed us a session id; the client sends it back on every request
    assert started["diagnostics"]["transport"] == "http"
    assert started["diagnostics"]["sessionId"]

    with pytest.raises(McpConfigError) as refused:
        manager.call("mcp.loopback", "echo", {"message": "hi"})
    assert "has not been approved" in str(refused.value)

    manager.approve_tools("mcp.loopback")
    result = manager.call("mcp.loopback", "echo", {"message": "hi"})
    assert result["text"] == "echo: hi"
    assert result["isError"] is False
    assert result["trusted"] is False
    assert manager.stop("mcp.loopback")["stopped"] is True


def test_spec_never_contains_the_client_secret(manager, loopback):
    spec = _http_spec(manager, loopback)
    config = spec.to_config()
    assert config["oauth"]["secretName"] == "clientSecret"
    assert loopback["clientSecret"] not in json.dumps(config)
    assert loopback["clientSecret"] not in json.dumps(manager.status(), ensure_ascii=False)


def test_missing_secret_refuses_to_start(manager, loopback):
    manager.save_spec(
        ServerSpec.from_config(
            {
                "id": "mcp.loopback",
                "transport": "http",
                "url": f"{loopback['base']}/mcp",
                "allowLoopback": True,
                "oauth": {
                    "tokenUrl": f"{loopback['base']}/token",
                    "clientId": loopback["clientId"],
                    "scopes": ["mcp.read"],
                    "secretName": "clientSecret",
                },
            },
            cwd=REPO,
        )
    )
    with pytest.raises(McpConfigError) as refused:
        manager.start("mcp.loopback")
    assert "no client secret is stored" in str(refused.value)


def test_wrong_secret_is_refused_by_the_authorization_server(manager, loopback):
    manager.secrets.put("mcp.loopback", "clientSecret", "not-the-secret")
    manager.save_spec(
        ServerSpec.from_config(
            {
                "id": "mcp.loopback",
                "transport": "http",
                "url": f"{loopback['base']}/mcp",
                "allowLoopback": True,
                "oauth": {
                    "tokenUrl": f"{loopback['base']}/token",
                    "clientId": loopback["clientId"],
                    "scopes": ["mcp.read"],
                    "secretName": "clientSecret",
                },
            },
            cwd=REPO,
        )
    )
    with pytest.raises(Exception) as refused:
        manager.start("mcp.loopback")
    assert "refused the token request" in str(refused.value) or "401" in str(refused.value)


def test_scope_beyond_the_grant_is_refused(manager, loopback):
    manager.secrets.put("mcp.loopback", "clientSecret", loopback["clientSecret"])
    manager.save_spec(
        ServerSpec.from_config(
            {
                "id": "mcp.loopback",
                "transport": "http",
                "url": f"{loopback['base']}/mcp",
                "allowLoopback": True,
                "oauth": {
                    "tokenUrl": f"{loopback['base']}/token",
                    "clientId": loopback["clientId"],
                    "scopes": ["mcp.read", "mcp.admin"],
                    "secretName": "clientSecret",
                },
            },
            cwd=REPO,
        )
    )
    with pytest.raises(Exception) as refused:
        manager.start("mcp.loopback")
    assert "refused the token request" in str(refused.value)


def test_loopback_requires_an_explicit_opt_in(manager):
    with pytest.raises(McpConfigError) as refused:
        ServerSpec.from_config(
            {"id": "mcp.loopback", "transport": "http", "url": "http://127.0.0.1:9/mcp"}, cwd=REPO
        )
    assert "allowLoopback" in str(refused.value)


def test_plain_http_to_a_public_host_is_refused(manager):
    with pytest.raises(McpConfigError) as refused:
        ServerSpec.from_config(
            {"id": "mcp.public", "transport": "http", "url": "http://example.com/mcp"}, cwd=REPO
        )
    assert "loopback" in str(refused.value)


def test_https_to_a_metadata_endpoint_is_refused(manager):
    with pytest.raises(McpConfigError) as refused:
        ServerSpec.from_config(
            {"id": "mcp.meta", "transport": "http", "url": "https://169.254.169.254/latest"}, cwd=REPO
        )
    assert "blocked" in str(refused.value)
