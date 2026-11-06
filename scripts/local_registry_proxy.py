"""Local plain-HTTP registry for Cargo (build-time workaround).

The DSH sandbox blocks SChannel, so Cargo's libcurl cannot do TLS on this
machine:

    [35] SSL connect error (schannel: AcquireCredentialsHandle failed:
    SEC_E_NO_CREDENTIALS (0x8009030e))

A CONNECT proxy does not help, because Cargo would still perform TLS itself
inside the tunnel. This script instead speaks plain HTTP to Cargo and does the
TLS leg in Python (whose OpenSSL stack works), rewriting the sparse index `dl`
URL so crate downloads also stay on loopback.

Routes
------
    GET /index/config.json                 -> rewritten sparse config
    GET /index/<prefix>/<name>             -> upstream sparse index entry
    GET /crates/<name>/<version>/download  -> upstream .crate bytes

This is a build aid only; it never ships inside the product.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

UPSTREAM = os.environ.get("RF_REGISTRY_UPSTREAM", "https://rsproxy.cn")
CACHE_DIR = Path(os.environ.get("RF_REGISTRY_CACHE", ".tools/registry-cache"))
USER_AGENT = "researchforge-local-registry/1.0"


def fetch(url: str) -> tuple[int, bytes, str]:
    """GET a URL with a few retries.

    The upstream occasionally closes a fresh keep-alive connection without a
    response ("Remote end closed connection without response"); retrying is the
    documented workaround and keeps Cargo's requests reliable.
    """
    last: tuple[int, bytes, str] = (502, b"no attempt made", "text/plain")
    for attempt in range(4):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return response.status, response.read(), response.headers.get("Content-Type", "text/plain")
        except urllib.error.HTTPError as exc:  # propagate the real status
            last = (exc.code, exc.read(), exc.headers.get("Content-Type", "text/plain"))
            if exc.code < 500:
                return last
        except Exception as exc:  # noqa: BLE001 - reported to cargo as 502
            last = (502, str(exc).encode(), "text/plain")
        time.sleep(0.4 * (attempt + 1))
    return last


def cached(name: str, url: str) -> tuple[int, bytes, str]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / name
    if path.is_file():
        return 200, path.read_bytes(), "application/octet-stream"
    status, body, content_type = fetch(url)
    if status == 200:
        tmp = path.with_suffix(".part")
        tmp.write_bytes(body)
        tmp.rename(path)
    return status, body, content_type


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    port = 8899

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003 - signature fixed
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        path = urllib.parse.urlparse(self.path).path

        if path == "/index/config.json":
            payload = {
                "dl": f"http://127.0.0.1:{self.port}/crates",
                "api": f"{UPSTREAM}/api/v1",
            }
            self._send(200, json.dumps(payload).encode(), "application/json")
            return

        if path.startswith("/index/"):
            rest = path[len("/index/") :]
            url = f"{UPSTREAM}/index/{rest}"
            status, body, content_type = fetch(url)
            self._send(status, body, content_type)
            return

        if path.startswith("/crates/"):
            rest = path[len("/crates/") :]
            parts = [p for p in rest.split("/") if p]
            if len(parts) < 2:
                self._send(400, b"expected /crates/<name>/<version>/download", "text/plain")
                return
            url = f"{UPSTREAM}/api/v1/crates/{parts[0]}/{parts[1]}/download"
            safe_name = f"{parts[0]}-{parts[1]}.crate"
            status, body, content_type = cached(safe_name, url)
            self._send(status, body, content_type or "application/octet-stream")
            return

        self._send(404, b"not found", "text/plain")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8899)
    args = parser.parse_args()
    Handler.port = args.port
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"local registry on http://127.0.0.1:{args.port}/index/ (upstream {UPSTREAM})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
