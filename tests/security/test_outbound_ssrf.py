"""P2-13: every hop of an outbound request is re-validated against the SSRF rules.

The transport is injected, so these tests describe the decision logic exactly: which URLs are
allowed, what happens when a public host redirects into the cloud metadata endpoint, and what
happens when the redirect chain loops.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from runtime.mcp.outbound import (  # noqa: E402
    MAX_REDIRECTS,
    OutboundError,
    safe_request,
    validate,
)


def _opener(*responses):
    calls = []

    def send(url, method, body, headers, timeout):
        calls.append((url, method))
        status, extra = responses[min(len(calls) - 1, len(responses) - 1)]
        return status, extra, b""

    return send, calls


def test_a_private_host_is_refused_before_any_socket_is_opened():
    send, calls = _opener((200, {}))
    with pytest.raises(OutboundError):
        safe_request("http://127.0.0.1:8080/mcp", opener=send)
    assert calls == []  # nothing left the process


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/mcp",
        "https://localhost/mcp",
        "https://169.254.169.254/latest/meta-data/",
        "https://metadata.google.internal/computeMetadata/v1/",
        "https://10.0.0.5/",
        "https://user:pass@example.com/",
    ],
)
def test_the_validator_refuses_ssrf_shapes(url):
    with pytest.raises(OutboundError):
        validate(url)


def test_a_public_host_that_redirects_into_metadata_is_refused():
    send, calls = _opener((302, {"location": "http://169.254.169.254/latest/meta-data/"}))
    with pytest.raises(OutboundError):
        safe_request("https://example.com/mcp", opener=send)
    assert len(calls) == 1  # the second hop was never requested


def test_a_redirect_to_another_public_host_is_followed_and_recorded():
    def send(url, method, body, headers, timeout):
        if url == "https://example.com/mcp":
            return 302, {"location": "/v2/mcp"}, b""
        return 200, {"content-type": "application/json"}, b'{"ok": true}'

    response = safe_request("https://example.com/mcp", opener=send)
    assert response.status == 200
    assert response.body == b'{"ok": true}'
    assert response.hops == ["https://example.com/mcp", "https://example.com/v2/mcp"]


def test_a_redirect_loop_is_capped():
    calls = []

    def send(url, method, body, headers, timeout):
        calls.append(url)
        return 307, {"location": "/again"}, b""

    with pytest.raises(OutboundError, match=f"more than {MAX_REDIRECTS} redirects"):
        safe_request("https://example.com/again", opener=send)
    assert len(calls) == MAX_REDIRECTS + 1


def test_an_oversized_body_is_refused():
    from runtime.mcp import outbound

    oversized = b"x" * (outbound.MAX_BODY_BYTES + 1)

    def send(url, method, body, headers, timeout):
        return 200, {}, oversized

    with pytest.raises(OutboundError, match="2 MiB"):
        safe_request("https://example.com/big", opener=send)


def test_a_redirect_without_a_location_is_refused():
    send, _ = _opener((302, {}))
    with pytest.raises(OutboundError, match="without a location"):
        safe_request("https://example.com/mcp", opener=send)
