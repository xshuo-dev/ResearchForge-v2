"""Real WebSocket transport: signed handshake, offers, events, reconnect (P5-08, P5-16).

These tests run a real uvicorn server on loopback and drive it with the same
outbound connector the desktop uses, so nothing here passes on a mock socket.
"""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
import uuid

import pytest

from tests.cloud.support import new_public_key, one
from runtime.cloud.app import create_app
from runtime.cloud.deskconn import DeviceConnector, allow_plaintext


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture()
def live_server(settings):
    """A real uvicorn instance; the fixture returns its base URL."""

    import uvicorn

    app = create_app(settings)
    port = _free_port()
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="error",
        lifespan="off",
        ws="auto",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 30
    while time.time() < deadline and not server.started:
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("uvicorn did not start")
    try:
        yield {"url": f"http://127.0.0.1:{port}", "ws": f"ws://127.0.0.1:{port}/v1/devices/ws", "server": server}
    finally:
        server.should_exit = True
        thread.join(timeout=20)


def _paired_device(client, account) -> dict:
    acc = account()
    private_key, public_key = new_public_key()
    started = acc.post(
        "/v1/devices/pairing",
        {"workspaceId": acc.workspace_id, "deviceName": "Desk", "publicKey": public_key},
    )
    assert started.status_code == 200, started.text
    done = acc.post(
        "/v1/devices/pairing/complete",
        {"code": started.json()["code"], "workspaceId": acc.workspace_id},
    )
    assert done.status_code == 200, done.text
    return {"account": acc, "device": done.json(), "private_key": private_key, "public_key": public_key}


def test_plaintext_is_only_allowed_on_loopback():
    assert allow_plaintext("wss://cloud.example/v1/devices/ws")
    assert allow_plaintext("ws://127.0.0.1:8000/v1/devices/ws")
    assert allow_plaintext("ws://localhost/v1/devices/ws")
    assert not allow_plaintext("ws://evil.example/v1/devices/ws")
    assert not allow_plaintext("http://127.0.0.1/v1/devices/ws")
    with pytest.raises(ValueError):
        DeviceConnector("ws://evil.example/v1/devices/ws", device_id="d", private_key="k")


def test_signed_handshake_delivers_offers_and_accepts_events(live_server, client, account, db):
    paired = _paired_device(client, account)
    acc, device = paired["account"], paired["device"]
    device_id = device["deviceId"]

    offered = acc.post(
        "/v1/sync/offers",
        {
            "workspaceId": acc.workspace_id,
            "deviceId": device_id,
            "title": "Run in the lab",
            "payload": {"task": "experiment"},
        },
    )
    assert offered.status_code == 200, offered.text

    offers: list[dict] = []
    delivered: list[dict] = []

    async def scenario() -> dict:
        async def on_offer(offer: dict) -> None:
            offers.append(offer)

        async def on_event(event: dict) -> None:
            delivered.append(event)

        connector = DeviceConnector(
            live_server["ws"],
            device_id=device_id,
            private_key=paired["private_key"],
            on_offer=on_offer,
            on_event=on_event,
        )
        runner = asyncio.create_task(connector.run(max_attempts=1))
        for _ in range(200):
            if connector.state.connected:
                break
            await asyncio.sleep(0.05)
        assert connector.state.connected, connector.state.describe()

        await connector.request_offers()
        for _ in range(100):
            if offers:
                break
            await asyncio.sleep(0.05)
        assert offers and offers[0]["title"] == "Run in the lab"

        await connector.send_events(
            [
                {"kind": "tool.started", "payload": {"tool": "python", "api_key": "sk-should-vanish"}},
                {"kind": "task.completed", "payload": {"ok": True}},
            ]
        )
        for _ in range(100):
            if connector.state.acked_seq >= 2:
                break
            await asyncio.sleep(0.05)
        assert connector.state.acked_seq == 2, connector.state.describe()

        await connector.ack(1)
        for _ in range(20):
            await asyncio.sleep(0.05)
        await connector.stop()
        await runner
        return connector.state.describe()

    state = asyncio.run(scenario())
    assert state["sent"] >= 3
    assert state["received"] >= 2

    replay = acc.get(
        "/v1/sync/events",
        params={"workspaceId": acc.workspace_id, "deviceId": device_id, "sinceSeq": 1},
    ).json()
    assert replay["ackedSeq"] == 1
    assert [item["seq"] for item in replay["events"]] == [2]
    assert replay["events"][0]["payload"] == {"ok": True}

    stored = acc.get(
        "/v1/sync/events",
        params={"workspaceId": acc.workspace_id, "deviceId": device_id, "sinceSeq": 0},
    ).json()
    assert [item["seq"] for item in stored["events"]] == [2]
    assert stored["events"][0]["payload"] == {"ok": True}

    # The first event is behind the ack cursor, so read it from the table itself.
    with db.read() as conn:
        payload = one(
            conn,
            "SELECT payload FROM event_envelope WHERE device_id = :d AND seq = 1",
            d=device_id,
        )[0]
    rendered = json.dumps(payload) if isinstance(payload, (dict, list)) else str(payload)
    assert "sk-should-vanish" not in rendered, rendered
    assert "<redacted>" in rendered


def test_bad_signature_is_refused(live_server, client, account):
    paired = _paired_device(client, account)
    device_id = paired["device"]["deviceId"]
    wrong_private, _ = new_public_key()

    async def scenario() -> dict:
        connector = DeviceConnector(
            live_server["ws"], device_id=device_id, private_key=wrong_private
        )
        result = await connector.run(max_attempts=1)
        return result.describe()

    state = asyncio.run(scenario())
    assert state["connected"] is False
    assert "signature" in (state["lastError"] or "").lower() or "refused" in (state["lastError"] or "").lower()


def test_reconnect_after_server_drop_uses_backoff(live_server, client, account):
    paired = _paired_device(client, account)
    device_id = paired["device"]["deviceId"]
    drops = {"count": 0}

    async def connect(url):
        import websockets

        drops["count"] += 1
        if drops["count"] > 1:
            raise OSError("control plane is restarting")
        socket_handle = await websockets.connect(url, open_timeout=10)
        return socket_handle

    async def scenario() -> tuple[dict, list[float]]:
        sleeps: list[float] = []

        async def fake_sleep(delay: float) -> None:
            sleeps.append(delay)
            if len(sleeps) >= 3:
                connector._stop.set()
            await asyncio.sleep(0)

        connector = DeviceConnector(
            live_server["ws"], device_id=device_id, private_key=paired["private_key"], connect=connect
        )
        runner = asyncio.create_task(connector.run())
        await asyncio.sleep(0.2)
        for _ in range(200):
            if not connector.state.connected and len(sleeps) >= 3:
                break
            await asyncio.sleep(0.02)
        await connector.stop()
        await runner
        return connector.state.describe(), sleeps

    # Patch asyncio.sleep only inside the connector's module namespace.
    import runtime.cloud.deskconn as deskconn

    original = deskconn.asyncio.sleep
    sleeps_seen: list[float] = []

    async def recording_sleep(delay: float) -> None:
        sleeps_seen.append(delay)
        if len(sleeps_seen) >= 3:
            raise asyncio.CancelledError()

    deskconn.asyncio.sleep = recording_sleep
    try:
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(scenario())
    finally:
        deskconn.asyncio.sleep = original

    assert sleeps_seen, "the connector never waited"
    assert all(delay <= 30.0 for delay in sleeps_seen)


def test_connector_backoff_grows_and_is_capped():
    import random as random_module

    connector = DeviceConnector(
        "wss://example.invalid/v1/devices/ws",
        device_id="dev",
        private_key="unused",
        random_source=random_module.Random(7),
    )
    delays = [connector.backoff(attempt) for attempt in range(1, 12)]
    assert delays[0] < delays[3]
    assert max(delays) <= 30.0
    assert all(delay > 0 for delay in delays)
