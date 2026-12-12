"""Device transport: the desktop dials out, the cloud never dials in (P5-08, P5-10).

The handshake is a signed hello frame rather than a cookie because the desktop is
not a browser: it holds an Ed25519 key pair whose public half was registered
during pairing. A replay is refused by the timestamp window and the nonce cache.
"""

from __future__ import annotations
import logging
import sys

import time
from typing import Dict, Set

from fastapi import WebSocket, WebSocketDisconnect

from .security import constant_time_equals, fingerprint, verify
from .sync import SyncError

CLOCK_SKEW_SECONDS = 120
MAX_NONCES = 4096
MAX_EVENTS_PER_FRAME = 50



_log = logging.getLogger(__name__)
class WsRefused(Exception):
    def __init__(self, message: str, *, close_code: int = 4401):
        super().__init__(message)
        self.message = message
        self.close_code = close_code


class NonceCache:
    """Bounded replay guard; the newest nonces win because devices reconnect often."""

    def __init__(self, capacity: int = MAX_NONCES):
        self.capacity = capacity
        self._seen: Set[str] = set()
        self._order: list[str] = []

    def check_and_add(self, device_id: str, nonce: str) -> None:
        key = f"{device_id}:{nonce}"
        if key in self._seen:
            raise WsRefused("nonce was already used", close_code=4409)
        self._seen.add(key)
        self._order.append(key)
        while len(self._order) > self.capacity:
            self._seen.discard(self._order.pop(0))


def _hello_payload(device_id: str, ts: int, nonce: str) -> bytes:
    return f"{device_id}|{ts}|{nonce}".encode("utf-8")


def authenticate(container, hello: dict, nonces: NonceCache) -> dict:
    device_id = str(hello.get("deviceId") or "")
    signature = str(hello.get("signature") or "")
    nonce = str(hello.get("nonce") or "")
    try:
        ts = int(hello.get("ts") or 0)
    except (TypeError, ValueError):
        raise WsRefused("hello.ts must be an integer")
    if not device_id or not signature or not nonce:
        raise WsRefused("hello needs deviceId, signature and nonce")
    if abs(time.time() - ts) > CLOCK_SKEW_SECONDS:
        raise WsRefused("hello.ts is outside the allowed window", close_code=4408)

    device = container.devices.load(device_id=device_id)
    if device.state != "approved":
        raise WsRefused(f"device is {device.state}", close_code=4403)
    if not constant_time_equals(fingerprint(device.public_key), device.fingerprint):
        raise WsRefused("stored fingerprint does not match the key", close_code=4401)
    if not verify(device.public_key, _hello_payload(device_id, ts, nonce), signature):
        raise WsRefused("signature did not verify", close_code=4401)
    nonces.check_and_add(device_id, nonce)
    return device


def register(container, app) -> NonceCache:
    nonces = NonceCache()

    @app.websocket("/v1/devices/ws")
    async def device_socket(socket: WebSocket):
        await socket.accept()
        try:
            hello = await socket.receive_json()
            device = authenticate(container, hello, nonces)
        except WsRefused as exc:
            await socket.send_json({"type": "refused", "message": exc.message})
            await socket.close(code=exc.close_code)
            return
        except (WebSocketDisconnect, ValueError):
            await socket.close(code=4400)
            return

        device_id = device.id
        workspace_id = device.workspace_id
        await socket.send_json({"type": "ready", "deviceId": device_id, "ackedSeq": _acked(container, device_id)})
        try:
            while True:
                frame = await socket.receive_json()
                kind = frame.get("type")
                if kind == "ping":
                    await socket.send_json({"type": "pong"})
                elif kind == "ack":
                    seq = int(frame.get("seq") or 0)
                    container.sync.ack(
                        workspace_id=workspace_id, device_id=device_id, up_to_seq=seq
                    )
                    await socket.send_json({"type": "acked", "ackedSeq": _acked(container, device_id)})
                elif kind == "events":
                    events = frame.get("events") or []
                    if len(events) > MAX_EVENTS_PER_FRAME:
                        await socket.send_json({"type": "error", "message": "too many events in one frame"})
                        continue
                    stored = container.sync.append_events(
                        workspace_id=workspace_id,
                        device_id=device_id,
                        events=[{"kind": item.get("kind", "unknown"), "payload": item.get("payload") or {}} for item in events],
                    )
                    await socket.send_json({"type": "stored", "latestSeq": stored[-1]["seq"] if stored else 0})
                elif kind == "offers":
                    pending = container.sync.pending_offers(workspace_id=workspace_id, device_id=device_id)
                    await socket.send_json({"type": "offers", "offers": pending})
                else:
                    await socket.send_json({"type": "error", "message": f"unknown frame type {kind!r}"})
        except WebSocketDisconnect:
            return
        except SyncError as exc:
            # A refused frame must not kill the session silently.
            await socket.send_json({"type": "error", "message": str(exc)})
            await socket.close(code=4400)
            return
        except Exception as exc:  # pragma: no cover - unexpected transport failure  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            _log.debug("suppressed exception at %s:%d: %s", __name__, 131, sys.exc_info()[1])
            await socket.send_json({"type": "error", "message": f"{type(exc).__name__}: {exc}"})
            await socket.close(code=1011)
            return

    return nonces


def _acked(container, device_id: str) -> int:
    with container.db.read() as conn:
        row = conn.execute(
            __import__("sqlalchemy").text("SELECT acked_seq FROM sync_ack WHERE device_id = :d"),
            {"d": device_id},
        ).fetchone()
    return 0 if row is None else int(row[0])
