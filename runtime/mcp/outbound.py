"""P2-13: outbound HTTP for MCP-style extensions, with SSRF closed off.

The transport itself (P2-12) stays disabled because OAuth cannot be verified offline, but the
defensive half is real and testable today: every URL - the initial one and *every* redirect hop
- goes through the same validator, so a public endpoint cannot bounce the harness into
``169.254.169.254`` or ``localhost``.

Redirects are followed by hand rather than by urllib: an automatic redirect is exactly how a
"safe" URL becomes an unsafe one.
"""

from __future__ import annotations

import http.client
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urljoin, urlsplit

from runtime.mcp.manager import McpConfigError, check_outbound_url

MAX_REDIRECTS = 3
MAX_BODY_BYTES = 2 * 1024 * 1024
REDIRECT_CODES = {301, 302, 303, 307, 308}
DEFAULT_TIMEOUT = 20.0


class OutboundError(RuntimeError):
    """A request the harness refuses to make, or a response it refuses to finish."""


@dataclass
class OutboundResponse:
    url: str
    status: int
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    hops: list[str] = field(default_factory=list)

    def describe(self) -> dict:
        return {
            "url": self.url,
            "status": self.status,
            "bytes": len(self.body),
            "hops": list(self.hops),
            "contentType": self.headers.get("content-type", ""),
        }


def validate(url: str) -> str:
    """Reject anything the manager would refuse for a configured server."""

    try:
        check_outbound_url(url)
    except McpConfigError as error:  # unify the exception surface for callers
        raise OutboundError(str(error)) from error
    return url


def _send(url: str, method: str, body: bytes | None, headers: dict[str, str], timeout: float):
    parts = urlsplit(url)
    if parts.scheme != "https":  # validated already, but never build a plain socket
        raise OutboundError("only https is allowed")
    connection = http.client.HTTPSConnection(parts.hostname or "", parts.port, timeout=timeout)
    path = parts.path or "/"
    if parts.query:
        path = f"{path}?{parts.query}"
    try:
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        payload = response.read(MAX_BODY_BYTES + 1)
        return response.status, dict(response.getheaders()), payload
    finally:
        connection.close()


def safe_request(
    url: str,
    *,
    method: str = "GET",
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    opener: Callable[[str, str, bytes | None, dict[str, str], float], tuple[int, dict[str, str], bytes]] | None = None,
) -> OutboundResponse:
    """Fetch one URL, re-validating every redirect hop before it is followed."""

    send = opener or _send
    current = validate(url)
    hops = [current]
    headers = dict(headers or {})
    for _ in range(MAX_REDIRECTS + 1):
        status, response_headers, payload = send(current, method, body, headers, timeout)
        lowered = {key.lower(): value for key, value in response_headers.items()}
        if status in REDIRECT_CODES:
            location = lowered.get("location")
            if not location:
                raise OutboundError("the server sent a redirect without a location")
            target = validate(urljoin(current, location))
            hops.append(target)
            current = target
            body = None
            method = "GET" if status == 303 else method
            continue
        if len(payload) > MAX_BODY_BYTES:
            raise OutboundError("the response is larger than the 2 MiB limit")
        return OutboundResponse(url=current, status=status, headers=lowered, body=payload, hops=hops)
    raise OutboundError(f"more than {MAX_REDIRECTS} redirects")


__all__ = [
    "DEFAULT_TIMEOUT",
    "MAX_BODY_BYTES",
    "MAX_REDIRECTS",
    "OutboundError",
    "OutboundResponse",
    "safe_request",
    "validate",
]
