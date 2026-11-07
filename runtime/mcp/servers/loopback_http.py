"""A tiny loopback MCP server + OAuth 2.0 authorization server, used by the P2-12 tests.

This is a *test fixture process*, not a product feature: it exists so the HTTP transport and the
client-credentials flow can be exercised end to end without contacting any third party. It
speaks the Streamable HTTP shape (JSON-RPC over POST with an Mcp-Session-Id header) and issues
scope-limited tokens from ``/token``.
"""

from __future__ import annotations

import argparse
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

CLIENT_ID = "researchforge-test"
CLIENT_SECRET = "s3cret-for-tests-only"
GRANTED_SCOPES = {"mcp.read", "mcp.call"}
TOOLS = [
    {
        "name": "echo",
        "description": "Echo a message back; proves the round trip works.",
        "inputSchema": {
            "type": "object",
            "properties": {"message": {"type": "string"}},
            "required": ["message"],
        },
    }
]


class State:
    tokens: dict[str, set[str]] = {}
    sessions: set[str] = set()
    calls: list[dict] = []


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # keep the test output clean
        return

    def _json(self, status: int, payload: dict, extra: dict | None = None) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(length)

        if self.path == "/token":
            form = parse_qs(raw.decode("utf-8"))
            if form.get("grant_type", [""])[0] != "client_credentials":
                return self._json(400, {"error": "unsupported_grant_type"})
            if form.get("client_id", [""])[0] != CLIENT_ID or form.get("client_secret", [""])[0] != CLIENT_SECRET:
                return self._json(401, {"error": "invalid_client"})
            requested = set((form.get("scope", [""])[0] or "").split())
            granted = requested & GRANTED_SCOPES
            if requested - GRANTED_SCOPES:
                return self._json(400, {"error": "invalid_scope", "scope": " ".join(sorted(GRANTED_SCOPES))})
            token = secrets.token_hex(16)
            State.tokens[token] = granted
            return self._json(200, {"access_token": token, "token_type": "Bearer", "expires_in": 120, "scope": " ".join(sorted(granted))})

        if self.path.startswith("/mcp"):
            authorization = self.headers.get("authorization") or ""
            token = authorization.removeprefix("Bearer ").strip()
            scopes = State.tokens.get(token)
            if not scopes:
                return self._json(401, {"error": "invalid_token"})
            try:
                payload = json.loads(raw or b"{}")
            except json.JSONDecodeError:
                return self._json(400, {"error": "invalid_json"})
            method = payload.get("method")
            if method == "initialize":
                if "mcp.read" not in scopes:
                    return self._json(403, {"error": "insufficient_scope"})
                session = secrets.token_hex(8)
                State.sessions.add(session)
                return self._json(
                    200,
                    {"jsonrpc": "2.0", "id": payload.get("id"), "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "loopback-http", "version": "1.0.0"}}},
                    {"mcp-session-id": session},
                )
            if method == "notifications/initialized":
                return self._json(202, {})
            if method == "tools/list":
                if "mcp.read" not in scopes:
                    return self._json(403, {"error": "insufficient_scope"})
                return self._json(200, {"jsonrpc": "2.0", "id": payload.get("id"), "result": {"tools": TOOLS}})
            if method == "tools/call":
                if "mcp.call" not in scopes:
                    return self._json(403, {"error": "insufficient_scope"})
                params = payload.get("params") or {}
                State.calls.append(params)
                message = str((params.get("arguments") or {}).get("message") or "")
                return self._json(
                    200,
                    {
                        "jsonrpc": "2.0",
                        "id": payload.get("id"),
                        "result": {"content": [{"type": "text", "text": f"echo: {message}"}], "isError": False},
                    },
                )
            return self._json(400, {"error": "unknown_method", "method": method})

        return self._json(404, {"error": "not_found"})

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            return self._json(200, {"ok": True, "tokens": len(State.tokens), "calls": len(State.calls)})
        return self._json(404, {"error": "not_found"})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(json.dumps({"ready": True, "port": port, "clientId": CLIENT_ID, "clientSecret": CLIENT_SECRET}), flush=True)
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
