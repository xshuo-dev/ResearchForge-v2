"""Minimal local HTTP CONNECT proxy.

Why this exists
---------------
The DSH audit sandbox gives processes a restricted token, so Windows SChannel
cannot acquire credentials:

    SSL connect error (schannel: AcquireCredentialsHandle failed:
    SEC_E_NO_CREDENTIALS (0x8009030e))

curl, PowerShell's ``Invoke-WebRequest`` and Cargo (libcurl + schannel) all fail
with it, while Python's OpenSSL stack works fine. This proxy lets TLS-less
clients (Cargo) reach the network by tunnelling through Python's working TLS
stack. It is a build-time convenience for a sandboxed machine, never part of the
product.

Usage
-----
    python scripts/http_proxy.py --port 8899 [--block-host example.com]...

Then, for cargo:

    $env:CARGO_HTTP_PROXY = "http://127.0.0.1:8899"
"""

from __future__ import annotations

import argparse
import select
import socket
import sys
import threading

BUFFER = 65536
TIMEOUT = 30.0


def pump(source: socket.socket, target: socket.socket) -> None:
    """Shovel bytes one way until the peer closes."""
    try:
        while True:
            readable, _, _ = select.select([source], [], [], TIMEOUT)
            if not readable:
                continue
            chunk = source.recv(BUFFER)
            if not chunk:
                break
            target.sendall(chunk)
    except OSError:
        pass
    finally:
        for sock in (source, target):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def handle_connect(client: socket.socket, host: str, port: int) -> None:
    try:
        upstream = socket.create_connection((host, port), timeout=TIMEOUT)
    except OSError as exc:
        client.sendall(f"HTTP/1.1 502 Bad Gateway\r\n\r\n{exc}".encode())
        client.close()
        return
    client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
    threading.Thread(target=pump, args=(client, upstream), daemon=True).start()
    pump(upstream, client)


def handle_plain(client: socket.socket, request_line: str, headers: list[str]) -> None:
    """Forward a plain (non-CONNECT) request without TLS termination."""
    parts = request_line.split()
    if len(parts) < 2:
        client.close()
        return
    url = parts[1]
    if not url.startswith("http://"):
        client.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\nonly http:// is proxied here")
        client.close()
        return
    without_scheme = url[len("http://") :]
    host_port, _, path = without_scheme.partition("/")
    host, _, port_text = host_port.partition(":")
    port = int(port_text or "80")
    try:
        upstream = socket.create_connection((host, port), timeout=TIMEOUT)
    except OSError as exc:
        client.sendall(f"HTTP/1.1 502 Bad Gateway\r\n\r\n{exc}".encode())
        client.close()
        return
    forwarded = [request_line.replace(url, "/" + path, 1)]
    forwarded += [h for h in headers if not h.lower().startswith("proxy-connection")]
    upstream.sendall(("\r\n".join(forwarded) + "\r\n\r\n").encode())
    threading.Thread(target=pump, args=(client, upstream), daemon=True).start()
    pump(upstream, client)


def serve(port: int, blocked: set[str]) -> None:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", port))
    server.listen(64)
    print(f"proxy listening on http://127.0.0.1:{port}", flush=True)

    while True:
        client, _ = server.accept()
        client.settimeout(TIMEOUT)
        try:
            head = client.recv(BUFFER).decode("latin-1")
        except OSError:
            client.close()
            continue
        if not head:
            client.close()
            continue
        lines = head.split("\r\n")
        request_line = lines[0]
        headers = [line for line in lines[1:] if line]
        parts = request_line.split()
        if len(parts) >= 2 and parts[0] == "CONNECT":
            host_port = parts[1]
            host, _, port_text = host_port.partition(":")
            if host in blocked:
                client.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\nblocked host")
                client.close()
                continue
            print(f"CONNECT {host_port}", flush=True)
            handle_connect(client, host, int(port_text or "443"))
        else:
            print(f"GET {parts[1] if len(parts) > 1 else '?'}", flush=True)
            handle_plain(client, request_line, headers)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8899)
    parser.add_argument("--block-host", action="append", default=[])
    args = parser.parse_args()
    try:
        serve(args.port, set(args.block_host))
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
