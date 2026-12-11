"""/audit routes extracted from ``Sidecar.handle``.

Rule bodies are copied from server.py; only the receiver name `self` became
`server` (token-aware replacement). Free names keep resolving through the
namespace shim below. server.py imports this module lazily, avoiding cycles.
"""

from __future__ import annotations

from typing import Any

from . import server as _server

globals().update(
    {key: value for key, value in vars(_server).items()
     if not (key.startswith("__") and key.endswith("__"))}
)


def handle_audit(
    server: Any, method: str, parts: list[str], query: dict[str, list[str]], body: bytes
) -> tuple[int, dict[str, Any]] | None:
    if parts[1:] == ["audit"] and method == "POST":
        payload = server._json(body)
        server.store.audit(str(payload.get("action", "unknown"))[:80], str(payload.get("detail", "")))
        return HTTPStatus.OK, {"ok": True}

    if parts[1:] == ["audit"] and method == "GET":
        limit = int(query.get("limit", ["40"])[0])
        return HTTPStatus.OK, {"entries": server.store.audit_tail(max(1, min(limit, 500)))}

    return None
