"""Local PostgreSQL for tests and the pre-production control plane.

Why this module exists
----------------------
`pgserver` ships real PostgreSQL binaries, but it takes an *inter-process* lock in
`platformdirs.user_runtime_path('python_PostgresServer')`. On this machine that
resolves to `C:\\Users\\<user>\\AppData\\Local\\Temp\\python_PostgresServer`, which
cannot be created (`PermissionError: [WinError 5]`), so the first call to
`pgserver.get_server()` dies before PostgreSQL ever starts.

`platformdirs` does not read `TEMP`/`LOCALAPPDATA` on Windows (it asks the Win32
known-folder API), so redirecting the environment does not help. The module-level
class attribute is read when `pgserver.postgres_server` is imported, therefore we
patch `platformdirs.user_runtime_path` *before* that import and point every lock at
a directory inside the workspace.

This is a deliberate, documented workaround for a third-party packaging issue - not
a substitute for PostgreSQL. The server that `ensure_postgres()` returns is a real
`postgres` process; `SELECT version()` in the tests proves it.
"""

from __future__ import annotations
import logging
import sys

import os
import pathlib
import threading
from typing import Optional

_LOCK = threading.Lock()
_SERVER = None
_STARTED_FOR: Optional[pathlib.Path] = None



_log = logging.getLogger(__name__)
def _patch_platformdirs(runtime_root: pathlib.Path) -> None:
    """Point `pgserver`'s lock directory at the workspace (must run before import)."""

    import platformdirs

    if getattr(platformdirs, "_rf_patched", False):
        return

    def user_runtime_path(appname=None, appauthor=None, version=None, roaming=False, ensure_exists=False):
        target = runtime_root / (appname or "runtime")
        if ensure_exists:
            target.mkdir(parents=True, exist_ok=True)
        return target

    platformdirs.user_runtime_path = user_runtime_path  # type: ignore[assignment]
    platformdirs._rf_patched = True  # type: ignore[attr-defined]


def data_directory(root: pathlib.Path) -> pathlib.Path:
    return (root / "pgdata").resolve()


def ensure_postgres(root: pathlib.Path, *, shared: bool = True):
    """Start (or reuse) a local PostgreSQL server and return the pgserver handle.

    `shared=True` keeps one server per process so tests do not pay the start cost
    repeatedly; `cleanup()` stops it at the end of a run.
    """

    global _SERVER, _STARTED_FOR

    runtime_root = (root / "pgruntime").resolve()
    runtime_root.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        if shared and _SERVER is not None and _STARTED_FOR == runtime_root:
            return _SERVER

        _patch_platformdirs(runtime_root)
        import pgserver

        pgdata = data_directory(root)
        pgdata.parent.mkdir(parents=True, exist_ok=True)
        server = pgserver.get_server(str(pgdata), cleanup_mode="stop")
        if shared:
            _SERVER = server
            _STARTED_FOR = runtime_root
        return server


def uri_for(root: pathlib.Path, *, shared: bool = True) -> str:
    return ensure_postgres(root, shared=shared).get_uri()


def cleanup() -> None:
    """Stop the shared server (safe to call when nothing was started)."""

    global _SERVER, _STARTED_FOR
    with _LOCK:
        server, _SERVER, _STARTED_FOR = _SERVER, None, None
    if server is not None:
        try:
            server.cleanup()
        except Exception:  # pragma: no cover - cleanup must never fail a test run  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            _log.debug("suppressed exception at %s:%d: %s", __name__, 96, sys.exc_info()[1])
            pass


def sqlalchemy_url(root: pathlib.Path, *, shared: bool = True) -> str:
    """SQLAlchemy URL for the local server (`postgresql+psycopg://...`)."""

    uri = uri_for(root, shared=shared)
    if uri.startswith("postgresql://"):
        return "postgresql+psycopg://" + uri[len("postgresql://") :]
    return uri


def is_available() -> bool:
    """True when the pgserver binaries can be located (no server started)."""

    try:
        _patch_platformdirs((pathlib.Path(os.getcwd()) / ".tools" / "pgruntime").resolve())
        import pgserver  # noqa: F401
    except Exception:  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
        _log.debug("suppressed exception at %s:%d: %s", __name__, 115, sys.exc_info()[1])
        return False
    return True
