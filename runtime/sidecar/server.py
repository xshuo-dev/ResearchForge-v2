"""ResearchForge local sidecar: loopback HTTP with a per-launch token.

Threat model for P0-C (and the rules that keep it honest):

* The listener binds `127.0.0.1` on an ephemeral port chosen by the OS. It is never
  reachable from another host, and the port is not written anywhere on disk.
* Every request must carry the token the Tauri shell generated for this launch.
  The token lives only in the parent process memory and in this process's
  environment; it is never logged.
* Requests that look like a browser (`Origin`/`Sec-Fetch-Site` present) are refused
  outright, so a random web page cannot talk to this port even if it guesses it.
* The endpoint set is a small allowlist of read-only workspace queries plus local
  history/audit writes. There is no generic shell, no arbitrary file read, and no
  path parameter that can escape the workspaces root.
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import socket
import sys
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

if __package__ in (None, ""):  # allow `python runtime/sidecar/server.py`
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from runtime.sidecar.store import Store  # type: ignore
    from runtime.sidecar import workspaces  # type: ignore
else:
    from .store import Store
    from . import workspaces

VERSION = "0.1.0"
MAX_BODY = 256 * 1024


class Sidecar:
    def __init__(self, root: Path, store: Store, token: str) -> None:
        self.root = root
        self.store = store
        self.token = token

    # -- routes ----------------------------------------------------------
    def handle(self, method: str, raw_path: str, body: bytes) -> tuple[int, dict[str, Any]]:
        url = urlparse(raw_path)
        parts = [segment for segment in url.path.split("/") if segment]
        query = parse_qs(url.query)
        if not parts or parts[0] != "v1":
            return HTTPStatus.NOT_FOUND, {"error": "unknown route"}

        if parts[1:] == ["health"] and method == "GET":
            return HTTPStatus.OK, {
                "ok": True,
                "version": VERSION,
                "pid": os.getpid(),
                "workspaces": str(self.root),
                "schema": workspaces.SCHEMA,
            }

        if parts[1:] == ["runs"] and method == "GET":
            return HTTPStatus.OK, {"runs": workspaces.list_runs(self.root)}

        if len(parts) == 4 and parts[1] == "runs" and parts[3] == "events" and method == "GET":
            try:
                return HTTPStatus.OK, workspaces.read_events(self.root, parts[2])
            except FileNotFoundError as error:
                return HTTPStatus.NOT_FOUND, {"error": str(error)}
            except ValueError as error:
                return HTTPStatus.BAD_REQUEST, {"error": str(error)}

        if parts[1:] == ["history"] and method == "GET":
            return HTTPStatus.OK, {"entries": self.store.history()}

        if parts[1:] == ["history", "open"] and method == "POST":
            payload = self._json(body)
            run_id = str(payload.get("runId", ""))
            if not workspaces.valid_run_id(run_id):
                return HTTPStatus.BAD_REQUEST, {"error": f"invalid run id: {run_id}"}
            return HTTPStatus.OK, self.store.record_open(
                run_id,
                str(payload.get("title", run_id))[:200],
                int(payload.get("records", 0)),
                str(payload.get("state", "unknown"))[:40],
            )

        if parts[1:] == ["history", "clear"] and method == "POST":
            return HTTPStatus.OK, {"cleared": self.store.clear_history()}

        if parts[1:] == ["audit"] and method == "POST":
            payload = self._json(body)
            self.store.audit(str(payload.get("action", "unknown"))[:80], str(payload.get("detail", "")))
            return HTTPStatus.OK, {"ok": True}

        if parts[1:] == ["audit"] and method == "GET":
            limit = int(query.get("limit", ["40"])[0])
            return HTTPStatus.OK, {"entries": self.store.audit_tail(max(1, min(limit, 500)))}

        return HTTPStatus.NOT_FOUND, {"error": "unknown route"}

    @staticmethod
    def _json(body: bytes) -> dict[str, Any]:
        if not body:
            return {}
        try:
            value = json.loads(body)
        except json.JSONDecodeError:
            return {}
        return value if isinstance(value, dict) else {}


class Handler(BaseHTTPRequestHandler):
    server_version = f"ResearchForgeSidecar/{VERSION}"
    sidecar: Sidecar | None = None

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003 - stdlib signature
        # Keep stdout clean: the parent parses the first line for the ready ticket.
        sys.stderr.write("sidecar " + (fmt % args) + "\n")

    def _reject_origin(self) -> bool:
        if self.headers.get("Origin") or self.headers.get("Sec-Fetch-Site"):
            self._send(HTTPStatus.FORBIDDEN, {"error": "browser origins are not allowed"})
            return True
        return False

    def _authorised(self) -> bool:
        assert self.sidecar is not None
        header = self.headers.get("X-RF-Token", "")
        return bool(header) and hmac.compare_digest(header, self.sidecar.token)

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _dispatch(self, method: str) -> None:
        if self._reject_origin():
            return
        if not self._authorised():
            self._send(HTTPStatus.UNAUTHORIZED, {"error": "missing or invalid launch token"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            self._send(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "body too large"})
            return
        body = self.rfile.read(length) if length else b""
        try:
            status, payload = self.sidecar.handle(method, self.path, body)  # type: ignore[union-attr]
        except Exception as error:  # pragma: no cover - defensive boundary
            self._send(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(error).__name__}: {error}"})
            return
        self._send(status, payload)

    def do_GET(self) -> None:  # noqa: N802 - stdlib signature
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802 - stdlib signature
        self._dispatch("POST")


def serve(workspaces_root: Path, state_dir: Path, host: str, port: int, token: str) -> None:
    store = Store(state_dir / "researchforge.db")
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    actual = server.socket.getsockname()[1]
    Handler.sidecar = Sidecar(workspaces_root, store, token)
    sys.stdout.write(
        json.dumps(
            {
                "ready": True,
                "port": actual,
                "pid": os.getpid(),
                "host": host,
                "db": str(state_dir / "researchforge.db"),
            }
        )
        + "\n"
    )
    sys.stdout.flush()
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:  # pragma: no cover
        pass
    finally:
        server.server_close()
        store.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ResearchForge local sidecar")
    parser.add_argument("--workspaces", required=True, help="workspaces root (read-only)")
    parser.add_argument("--state-dir", required=True, help="directory for the SQLite database")
    parser.add_argument("--host", default="127.0.0.1", help="bind address (loopback only)")
    parser.add_argument("--port", type=int, default=0, help="0 lets the OS pick an ephemeral port")
    parser.add_argument("--print-token", action="store_true", help="debug only: print the token length")
    args = parser.parse_args(argv)

    if args.host not in ("127.0.0.1", "::1", "localhost"):
        print("refusing to bind a non-loopback address", file=sys.stderr)
        return 2
    token = os.environ.get("RF_SIDECAR_TOKEN", "")
    if len(token) < 32:
        print("RF_SIDECAR_TOKEN must be set with at least 32 characters", file=sys.stderr)
        return 2
    root = Path(args.workspaces).resolve()
    state = Path(args.state_dir).resolve()
    if not root.is_dir():
        print(f"workspaces root is not a directory: {root}", file=sys.stderr)
        return 2
    if args.print_token:
        print(f"token length {len(token)}", file=sys.stderr)
    serve(root, state, args.host, args.port, token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
