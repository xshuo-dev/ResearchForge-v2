"""Web -> Desktop round trip with two real users (P5-20).

The browser side is a real HTTP client; the desktop side is a real WebSocket
client signing the same handshake the shipped connector signs. Both run against
one live uvicorn instance backed by the real PostgreSQL test database.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import secrets
import socket
import threading
import time

import pytest

from tests.cloud.support import new_public_key
from runtime.cloud.app import create_app
from runtime.cloud.deskconn import hello_for


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture()
def live_server(settings):
    """A real uvicorn instance on loopback; returns its base URL."""

    import uvicorn

    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="error", lifespan="off")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 30
    while time.time() < deadline and not server.started:
        time.sleep(0.05)
    assert server.started, "uvicorn did not start"
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=20)


def _register(client, email: str) -> dict:
    assert client.post("/v1/auth/register", json={"email": email, "password": "correct horse battery"}).status_code == 202
    login = client.post("/v1/auth/login", json={"email": email, "password": "correct horse battery"})
    assert login.status_code == 200, login.text
    return login.json()


async def _desktop_session(ws_url: str, device_id: str, private_key: str, steps):
    """Sign the hello frame, then run the caller's frames in order."""

    import json

    import websockets

    async with websockets.connect(ws_url, open_timeout=20) as socket_ws:
        hello = hello_for(device_id, private_key, nonce=secrets.token_hex(16))
        await socket_ws.send(json.dumps(hello))
        ready = json.loads(await asyncio.wait_for(socket_ws.recv(), timeout=20))
        assert ready["type"] == "ready", ready
        return await steps(socket_ws, json)


def test_web_user_offers_work_to_a_paired_desktop_and_reads_its_results(live_server, settings, db):
    import httpx

    base = live_server
    stamp = int(time.time() * 1000)
    # One connection per request: uvicorn closes idle keep-alive sockets after a
    # few seconds and a reused socket then fails with WinError 10054.
    keep = {"Connection": "close"}
    owner = httpx.Client(base_url=base, timeout=30, headers=keep, trust_env=False)
    member = httpx.Client(base_url=base, timeout=30, headers=keep, trust_env=False)
    try:
        owner_session = _register(owner, f"owner-{stamp}@example.test")
        member_session = _register(member, f"member-{stamp}@example.test")
        owner_csrf = {"x-rf-csrf": owner_session["csrfToken"]}
        member_csrf = {"x-rf-csrf": member_session["csrfToken"]}
        workspace_id = owner_session["workspaces"][0]["workspaceId"]

        # The owner invites the second person into the workspace.
        joined = owner.post(
            f"/v1/workspaces/{workspace_id}/members",
            headers=owner_csrf,
            json={"userId": member_session["userId"], "role": "member"},
        )
        assert joined.status_code == 200, joined.text

        # The desktop (owner's machine) pairs, keeping its private key local.
        private_key, public_key = new_public_key()
        started = owner.post(
            "/v1/devices/pairing",
            headers=owner_csrf,
            json={"workspaceId": workspace_id, "deviceName": "Owner workstation", "publicKey": public_key},
        )
        assert started.status_code == 200, started.text
        completed = owner.post(
            "/v1/devices/pairing/complete",
            headers=owner_csrf,
            json={"code": started.json()["code"], "workspaceId": workspace_id},
        )
        assert completed.status_code == 200, completed.text
        device_id = completed.json()["deviceId"]

        # A plain member may not approve devices for the workspace.
        forbidden = member.post(
            f"/v1/devices/{device_id}/approve", headers=member_csrf, params={"workspaceId": workspace_id}
        )
        assert forbidden.status_code == 403

        # The member, from the web console, asks the desktop to run something.
        offered = member.post(
            "/v1/sync/offers",
            headers=member_csrf,
            json={
                "workspaceId": workspace_id,
                "deviceId": device_id,
                "title": "rerun the pilot analysis",
                "payload": {"script": "python analyse.py --seed 20261108"},
            },
        )
        assert offered.status_code == 200, offered.text
        offer_id = offered.json()["offerId"]

        ws_url = base.replace("http://", "ws://") + "/v1/devices/ws"

        async def deliver(socket_ws, json):
            await socket_ws.send(json.dumps({"type": "offers"}))
            inbox = json.loads(await asyncio.wait_for(socket_ws.recv(), timeout=20))
            assert inbox["type"] == "offers", inbox
            assert [item["offerId"] for item in inbox["offers"]] == [offer_id]
            assert inbox["offers"][0]["title"] == "rerun the pilot analysis"

            # The desktop approves, then reports progress and results.
            await socket_ws.send(
                json.dumps(
                    {
                        "type": "events",
                        "events": [
                            {"kind": "task.started", "payload": {"offerId": offer_id}},
                            {
                                "kind": "task.finished",
                                "payload": {"offerId": offer_id, "api_key": "sk-live-should-never-leave-home"},
                            },
                        ],
                    }
                )
            )
            stored = json.loads(await asyncio.wait_for(socket_ws.recv(), timeout=20))
            assert stored["type"] == "stored", stored
            assert stored["latestSeq"] == 2

            await socket_ws.send(json.dumps({"type": "ack", "seq": 2}))
            acked = json.loads(await asyncio.wait_for(socket_ws.recv(), timeout=20))
            assert acked == {"type": "acked", "ackedSeq": 2}
            return stored

        asyncio.run(_desktop_session(ws_url, device_id, private_key, deliver))

        # The device decision itself (approve) is device-scoped.
        decided = owner.post(
            f"/v1/sync/offers/{offer_id}/decision",
            headers=owner_csrf,
            json={"deviceId": device_id, "workspaceId": workspace_id, "approved": True},
        )
        assert decided.status_code == 200, decided.text

        # The desktop uploads one explicitly selected result file.
        content = b"seed,mean\n20261108,0.5\n"
        upload = owner.post(
            "/v1/sync/files",
            headers=owner_csrf,
            json={
                "workspaceId": workspace_id,
                "deviceId": device_id,
                "path": "results/run.csv",
                "contentType": "text/csv",
                "selected": True,
                "content": base64.b64encode(content).decode(),
            },
        )
        assert upload.status_code == 200, upload.text
        file_id = upload.json()["fileId"]

        # The web user reads it back and the bytes match what the desktop produced.
        fetched = member.get(f"/v1/sync/files/{file_id}", params={"workspaceId": workspace_id})
        assert fetched.status_code == 200, fetched.text
        assert fetched.content == content
        assert fetched.headers["x-rf-sha256"] == hashlib.sha256(content).hexdigest()

        # An acknowledged event is never replayed: the cursor is the ack, not the request.
        replay = member.get(
            "/v1/sync/events", params={"workspaceId": workspace_id, "deviceId": device_id, "sinceSeq": 0}
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()["events"] == []
        assert replay.json()["ackedSeq"] == 2

        # The events the desktop sent are what the server stored, with the key redacted.
        from sqlalchemy import text

        with db.read() as conn:
            stored = conn.execute(
                text("SELECT seq, kind, payload FROM event_envelope WHERE device_id = :d ORDER BY seq"),
                {"d": device_id},
            ).mappings().all()
        assert [int(row["seq"]) for row in stored] == [1, 2]
        assert stored[0]["kind"] == "task.started"
        assert stored[0]["payload"]["offerId"] == offer_id
        assert stored[1]["payload"]["api_key"] == "<redacted>"
    finally:
        owner.close()
        member.close()
