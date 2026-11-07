"""P2-12/P2-13: outbound URL rules and grant semantics for MCP.

P2-12 enabled the HTTP transport, so the SSRF gate now guards a real code path; it is still
tested directly here because the rule must hold even when no server is running.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from runtime.mcp.manager import BLOCKED_HOSTNAMES, McpConfigError, ServerSpec, check_outbound_url


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/mcp",
        "https://127.0.0.1/mcp",
        "https://localhost/mcp",
        "https://10.1.2.3/mcp",
        "https://192.168.1.10/mcp",
        "https://172.20.0.5/mcp",
        "https://169.254.169.254/latest/meta-data",
        "https://metadata.google.internal/computeMetadata/v1",
        "https://[::1]/mcp",
        "https://user:pass@example.com/mcp",
        "https:///nohost",
    ],
)
def test_outbound_urls_that_must_be_refused(url):
    with pytest.raises(McpConfigError):
        check_outbound_url(url)


def test_public_https_url_is_allowed():
    # example.com is the IANA reserved documentation host and is not in any blocked range.
    assert check_outbound_url("https://example.com/mcp") == "https://example.com/mcp"


def test_cloud_metadata_hosts_stay_on_the_blocklist():
    assert "metadata.google.internal" in BLOCKED_HOSTNAMES
    assert "instance-data" in BLOCKED_HOSTNAMES


def test_http_transport_needs_a_url(scratch):
    with pytest.raises(McpConfigError) as error:
        ServerSpec.from_config(
            {"id": "mcp.remote", "name": "Remote", "transport": "http", "command": ["python"]},
            scratch,
        )
    assert "needs a url" in str(error.value)


def test_unknown_transport_is_refused(scratch):
    with pytest.raises(McpConfigError) as error:
        ServerSpec.from_config(
            {"id": "mcp.remote", "name": "Remote", "transport": "carrier-pigeon", "command": ["python"]},
            scratch,
        )
    assert "not enabled in this build" in str(error.value)


@pytest.mark.parametrize("server_id", ["files", "mcp.", "MCP.Files", "mcp.f", "mcp.files/../x", ""])
def test_server_ids_must_be_shaped(server_id, scratch):
    with pytest.raises(McpConfigError):
        ServerSpec.from_config({"id": server_id, "command": ["python"]}, scratch)


def test_command_must_be_an_argv_list(scratch):
    with pytest.raises(McpConfigError):
        ServerSpec.from_config({"id": "mcp.files", "command": "python -m thing"}, scratch)
    with pytest.raises(McpConfigError):
        ServerSpec.from_config({"id": "mcp.files", "command": []}, scratch)


def test_env_values_must_be_strings(scratch):
    with pytest.raises(McpConfigError):
        ServerSpec.from_config({"id": "mcp.files", "command": ["python"], "env": {"A": 1}}, scratch)


def test_spec_round_trips_without_leaking_secret_values(scratch):
    spec = ServerSpec.from_config(
        {
            "id": "mcp.files",
            "name": "Files",
            "command": ["python", "-m", "x"],
            "env": {"GITHUB_TOKEN": "secret-value"},
            "approved": {"list_files": "a" * 64},
        },
        scratch,
    )
    config = spec.to_config()
    assert config["env"] == ["GITHUB_TOKEN"]  # names only, never values
    assert "secret-value" not in repr(config)
    assert config["approved"] == {"list_files": "a" * 64}
    assert Path(config["command"][0]) == Path("python")
