"""Health route, extracted from Sidecar.handle.

The rule body is unchanged apart from `self.root` becoming `server.root`, and the
module-level constants/imports it needs being listed explicitly.
"""

from __future__ import annotations

import os
from http import HTTPStatus
from typing import Any

from . import workspaces
from .server import VERSION  # type: ignore


def handle_health(
    server: Any, method: str, parts: list[str], query: dict[str, list[str]], body: bytes
) -> tuple[int, dict[str, Any]] | None:
    if parts[1:] == ["health"] and method == "GET":
        return HTTPStatus.OK, {
            "ok": True,
            "version": VERSION,
            "pid": os.getpid(),
            "workspaces": str(server.root),
            "schema": workspaces.SCHEMA,
        }
    return None
