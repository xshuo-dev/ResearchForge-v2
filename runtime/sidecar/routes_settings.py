"""/settings routes extracted from Sidecar.handle.

Body copied from server.py; only `self` -> `server` (token-aware). Free names
resolve through the namespace shim. server.py imports this lazily, no cycles.
"""

from __future__ import annotations

from typing import Any

from . import server as _server

globals().update({k: v for k, v in vars(_server).items() if not (k.startswith('__') and k.endswith('__'))})


def handle_settings(server: Any, method: str, parts: list[str], query: dict[str, list[str]], body: bytes) -> tuple[int, dict[str, Any]] | None:
    if parts[1:] == ["settings"] and method == "PUT":
        payload = server._json(body)
        key = str(payload.get("key", "")).strip()
        if not key:
            return HTTPStatus.BAD_REQUEST, {"error": "setting needs a key"}
        server.store.set_setting(key, str(payload.get("value", "")))
        server.store.audit("setting_changed", {"key": key, "value": str(payload.get("value", ""))[:120]})
        return HTTPStatus.OK, {"key": key, "value": server.store.get_setting(key)}

    return None
