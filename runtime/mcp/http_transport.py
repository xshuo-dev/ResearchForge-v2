"""P2-12: Streamable HTTP MCP transport, with OAuth 2.0 client credentials.

Two transports now exist: ``stdio`` (the default, P2-09) and ``http``. The HTTP transport speaks
JSON-RPC over POST with an ``Mcp-Session-Id`` header, which is what the Streamable HTTP
specification defines, and authenticates with an access token obtained from an OAuth 2.0
authorization server using the client-credentials grant.

Design decisions that matter:

* the token request asks for exactly the scopes the server spec declares - never "all";
* every request URL is validated by the same SSRF guard as the rest of the manager, and a
  loopback URL additionally requires an explicit ``allow_loopback`` opt-in so that a shipped
  build cannot be pointed at ``127.0.0.1`` by a catalogue entry;
* tokens are held in memory only and redacted from anything that reaches the audit log.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode, urljoin, urlsplit

from runtime.mcp.manager import McpConfigError, check_outbound_url
from runtime.mcp.protocol import McpError, ToolSpec

HTTP_PROTOCOL_VERSION = "2025-06-18"
TOKEN_TIMEOUT = 20.0
REQUEST_TIMEOUT = 30.0


def is_loopback(host: str) -> bool:
    return host in {"127.0.0.1", "localhost", "::1", "[::1]"}


def validate_http_url(url: str, *, allow_loopback: bool = False) -> str:
    """SSRF guard, plus the explicit loopback opt-in used by local development servers."""

    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        raise McpConfigError("the http transport only speaks http(s)")
    if scheme == "http" and not is_loopback(parts.hostname or ""):
        raise McpConfigError("plain http is only allowed for loopback addresses")
    if is_loopback(parts.hostname or ""):
        if not allow_loopback:
            raise McpConfigError(
                "loopback http transport requires allowLoopback: true on the server spec"
            )
        return url
    check_outbound_url(url)
    return url


@dataclass
class OAuthConfig:
    token_url: str
    client_id: str
    client_secret: str
    scopes: list[str] = field(default_factory=list)

    def describe(self) -> dict[str, Any]:
        # the secret never leaves this object in a serialised form
        return {
            "tokenUrl": self.token_url,
            "clientId": self.client_id,
            "scopes": list(self.scopes),
            "hasSecret": bool(self.client_secret),
        }


class OAuthClient:
    """Minimal client-credentials flow, scope-limited and token-cached in memory."""

    def __init__(self, config: OAuthConfig, *, sender=None) -> None:
        self.config = config
        self._token: str | None = None
        self._expires_at = 0.0
        self._sender = sender or _post_form

    def token(self, now: float) -> str:
        import time

        if self._token and now < self._expires_at:
            return self._token
        payload = {
            "grant_type": "client_credentials",
            "client_id": self.config.client_id,
            "client_secret": self.config.client_secret,
        }
        if self.config.scopes:
            payload["scope"] = " ".join(self.config.scopes)
        status, body = self._sender(self.config.token_url, payload, TOKEN_TIMEOUT)
        if status != 200:
            raise McpError(f"the authorization server refused the token request ({status})")
        try:
            document = json.loads(body)
        except json.JSONDecodeError as error:
            raise McpError("the authorization server did not return json") from error
        token = str(document.get("access_token") or "")
        if not token:
            raise McpError("the authorization server returned no access token")
        granted = str(document.get("scope") or "").split()
        for scope in self.config.scopes:
            if granted and scope not in granted:
                raise McpError(f"the access token is missing the {scope} scope")
        ttl = float(document.get("expires_in") or 300)
        self._token = token
        self._expires_at = now + max(30.0, ttl - 30.0)
        return token

    def forget(self) -> None:
        self._token = None
        self._expires_at = 0.0


@dataclass
class HttpSession:
    url: str
    client: Any  # McpManager, injected to keep this module import-cycle free
    oauth: OAuthClient | None = None
    protocol_version: str = HTTP_PROTOCOL_VERSION
    session_id: str = ""
    tools_list: list[ToolSpec] = field(default_factory=list)
    server_info: dict[str, Any] = field(default_factory=dict)

    def _post(self, payload: dict[str, Any], timeout: float = REQUEST_TIMEOUT) -> dict[str, Any]:
        import time

        headers = {"content-type": "application/json", "accept": "application/json, text/event-stream"}
        if self.oauth is not None:
            headers["authorization"] = f"Bearer {self.oauth.token(time.time())}"
        if self.session_id:
            headers["mcp-session-id"] = self.session_id
        status, body, response_headers = self.client.http_post(self.url, payload, headers, timeout)
        if status == 401 and self.oauth is not None:
            self.oauth.forget()
            raise McpError("the server rejected the access token")
        if status >= 400:
            raise McpError(f"the server answered {status}: {body[:200]!r}")
        for key, value in response_headers.items():
            if key.lower() == "mcp-session-id":
                self.session_id = value
        text = body.decode("utf-8", errors="replace")
        if text.startswith("event:"):
            for line in text.splitlines():
                if line.startswith("data:"):
                    text = line[5:].strip()
                    break
        try:
            return json.loads(text or "{}")
        except json.JSONDecodeError as error:
            raise McpError("the server did not return json-rpc") from error

    def start(self) -> dict[str, Any]:
        response = self._post(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": self.protocol_version,
                    "capabilities": {},
                    "clientInfo": {"name": "researchforge", "version": "0.1.0"},
                },
            }
        )
        result = response.get("result") or {}
        if not result:
            raise McpError(f"initialize failed: {response.get('error')}")
        self.server_info = result.get("serverInfo") or {}
        self.protocol_version = str(result.get("protocolVersion") or self.protocol_version)
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        listing = self._post({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tools = ((listing.get("result") or {}).get("tools")) or []
        self.tools_list = [
            ToolSpec(
                name=str(item.get("name") or ""),
                description=str(item.get("description") or ""),
                schema=item.get("inputSchema") or {},
            )
            for item in tools
        ]
        return {"serverInfo": self.server_info, "protocolVersion": self.protocol_version, "tools": self.tools_list}

    def call_tool(self, name: str, arguments: dict[str, Any], timeout: float = REQUEST_TIMEOUT) -> dict[str, Any]:
        response = self._post(
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": name, "arguments": arguments}},
            timeout,
        )
        if "error" in response:
            raise McpError(str(response["error"]))
        result = response.get("result") or {}
        content = result.get("content") or []
        text = "\n".join(str(part.get("text") or "") for part in content if isinstance(part, dict))
        return {"content": content, "text": text, "structured": result.get("structuredContent"), "isError": bool(result.get("isError"))}

    def stop(self) -> None:
        self.session_id = ""


def _post_form(url: str, payload: dict[str, str], timeout: float):
    """Default OAuth sender: https only, form encoded, no redirects followed."""

    import http.client

    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"}:
        raise McpError("the token endpoint must be http(s)")
    if parts.scheme == "http" and not is_loopback(parts.hostname or ""):
        raise McpError("plain http token endpoints are only allowed for loopback")
    connection_cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    connection = connection_cls(parts.hostname or "", parts.port, timeout=timeout)
    body = urlencode(payload).encode("ascii")
    try:
        connection.request(
            "POST",
            parts.path or "/",
            body=body,
            headers={"content-type": "application/x-www-form-urlencoded", "accept": "application/json"},
        )
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


__all__ = [
    "HTTP_PROTOCOL_VERSION",
    "HttpSession",
    "OAuthClient",
    "OAuthConfig",
    "is_loopback",
    "validate_http_url",
    "urljoin",
]
