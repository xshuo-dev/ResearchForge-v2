"""Outbound-only device connector used by the desktop sidecar (P5-08, P5-16).

The desktop never listens: it dials the control plane, signs a hello frame and
then pushes local event summaries upstream. Reconnects use exponential backoff
with jitter so a control-plane restart does not produce a thundering herd, and
event delivery is at-least-once with a local duplicate guard keyed by seq.
"""

from __future__ import annotations
import logging
import sys

import asyncio
import json
import random
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Optional

from .security import sign

DEFAULT_URL = "wss://cloud.researchforge.local/v1/devices/ws"
BACKOFF_START = 0.5
BACKOFF_CAP = 30.0
PING_SECONDS = 20.0



_log = logging.getLogger(__name__)
@dataclass
class ConnectorState:
    connected: bool = False
    attempts: int = 0
    sent: int = 0
    received: int = 0
    last_error: Optional[str] = None
    acked_seq: int = 0
    offers_seen: list = field(default_factory=list)

    def describe(self) -> dict:
        return {
            "connected": self.connected,
            "attempts": self.attempts,
            "sent": self.sent,
            "received": self.received,
            "lastError": self.last_error,
            "ackedSeq": self.acked_seq,
            "offers": len(self.offers_seen),
        }


def allow_plaintext(url: str) -> bool:
    """`ws://` is only acceptable on loopback; everything else must be TLS."""

    lowered = url.lower()
    if lowered.startswith("wss://"):
        return True
    if not lowered.startswith("ws://"):
        return False
    host = lowered[len("ws://") :].split("/", 1)[0].rsplit(":", 1)[0]
    return host in {"127.0.0.1", "localhost", "::1"}


def hello_for(device_id: str, private_key: str, *, nonce: str, ts: Optional[int] = None) -> dict:
    stamp = int(time.time() if ts is None else ts)
    payload = f"{device_id}|{stamp}|{nonce}".encode("utf-8")
    return {
        "type": "hello",
        "deviceId": device_id,
        "ts": stamp,
        "nonce": nonce,
        "signature": sign(private_key, payload),
    }


class DeviceConnector:
    """Dials out, never in. All state transitions are observable for the UI."""

    def __init__(
        self,
        url: str,
        *,
        device_id: str,
        private_key: str,
        on_offer: Optional[Callable[[dict], Awaitable[None]]] = None,
        on_event: Optional[Callable[[dict], Awaitable[None]]] = None,
        connect=None,
        random_source: Optional[random.Random] = None,
    ):
        if not allow_plaintext(url):
            raise ValueError("plaintext ws:// is only allowed on loopback; use wss://")
        self.url = url
        self.device_id = device_id
        self.private_key = private_key
        self.on_offer = on_offer
        self.on_event = on_event
        self.state = ConnectorState()
        self._connect = connect
        self._random = random_source or random.Random()
        self._seen_offers: set[str] = set()
        self._stop = asyncio.Event()
        self._socket = None

    # -- lifecycle -------------------------------------------------------
    async def _dial(self):
        if self._connect is not None:
            return await self._connect(self.url)
        import websockets

        return await websockets.connect(self.url, open_timeout=10, close_timeout=5)

    def backoff(self, attempt: int) -> float:
        """Exponential with jitter; the cap applies to the final delay, not the base."""

        base = BACKOFF_START * (2 ** max(0, attempt - 1))
        jittered = base * (0.5 + self._random.random())
        return max(0.05, min(BACKOFF_CAP, jittered))

    async def run(self, *, max_attempts: Optional[int] = None) -> ConnectorState:
        while not self._stop.is_set():
            self.state.attempts += 1
            try:
                self._socket = await self._dial()
                self.state.connected = True
                self.state.last_error = None
                nonce = f"{int(time.time() * 1000)}-{self._random.randrange(1 << 32)}"
                await self._socket.send(json.dumps(hello_for(self.device_id, self.private_key, nonce=nonce)))
                await self._serve()
            except Exception as exc:  # transport errors are expected during outages  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
                _log.debug("suppressed exception at %s:%d: %s", __name__, 125, sys.exc_info()[1])
                self.state.last_error = f"{type(exc).__name__}: {exc}"
            finally:
                self.state.connected = False
                await self._close_socket()
            if max_attempts is not None and self.state.attempts >= max_attempts:
                break
            if self._stop.is_set():
                break
            await asyncio.sleep(self.backoff(self.state.attempts))
        return self.state

    async def _close_socket(self) -> None:
        socket, self._socket = self._socket, None
        if socket is None:
            return
        try:
            await socket.close()
        except Exception:  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            _log.debug("suppressed exception at %s:%d: %s", __name__, 143, sys.exc_info()[1])
            pass

    async def stop(self) -> None:
        self._stop.set()
        await self._close_socket()

    # -- protocol --------------------------------------------------------
    async def _serve(self) -> None:
        socket = self._socket
        while True:
            raw = await socket.recv()
            message = json.loads(raw)
            self.state.received += 1
            kind = message.get("type")
            if kind == "ready":
                self.state.acked_seq = int(message.get("ackedSeq") or 0)
            elif kind == "refused":
                self.state.last_error = message.get("message") or "refused"
                raise RuntimeError(self.state.last_error)
            elif kind == "offers":
                for offer in message.get("offers", []):
                    offer_id = str(offer.get("offerId"))
                    if offer_id in self._seen_offers:
                        continue  # at-least-once delivery, exactly-once handling
                    self._seen_offers.add(offer_id)
                    self.state.offers_seen.append(offer_id)
                    if self.on_offer is not None:
                        await self.on_offer(offer)
            elif kind == "stored":
                self.state.acked_seq = int(message.get("latestSeq") or self.state.acked_seq)
            elif kind == "acked":
                self.state.acked_seq = int(message.get("ackedSeq") or self.state.acked_seq)
            elif message.get("events"):
                for event in message["events"]:
                    if self.on_event is not None:
                        await self.on_event(event)

    async def request_offers(self) -> None:
        if self._socket is None:
            raise RuntimeError("not connected")
        await self._socket.send(json.dumps({"type": "offers"}))
        self.state.sent += 1

    async def send_events(self, events: list[dict]) -> None:
        if self._socket is None:
            raise RuntimeError("not connected")
        await self._socket.send(json.dumps({"type": "events", "events": events}))
        self.state.sent += 1

    async def ack(self, seq: int) -> None:
        if self._socket is None:
            raise RuntimeError("not connected")
        await self._socket.send(json.dumps({"type": "ack", "seq": int(seq)}))
        self.state.sent += 1
