"""P7-18: a closed pilot with two devices and the browser console.

Honest scope: both device identities run on this one physical machine. They are separate
key pairs, separate WebSocket sessions and separate pairing codes, which is enough to prove
the protocol isolates devices from each other, but it is *not* the same as two physical PCs
and the report says so.

Everything else is real: a uvicorn process, the PostgreSQL control plane, the browser
console's HTTP calls, the device WebSocket protocol and the encrypted file store.
"""

from __future__ import annotations

import asyncio
import base64
import json
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
import uvicorn  # noqa: E402
import websockets  # noqa: E402

from runtime.cloud import pg  # noqa: E402
from runtime.cloud.app import create_app  # noqa: E402
from runtime.cloud.db import migrate  # noqa: E402
from runtime.cloud.deskconn import hello_for  # noqa: E402
from runtime.cloud.security import new_device_keypair  # noqa: E402
from runtime.cloud.settings import Settings, generate_master_key  # noqa: E402

WORK = ROOT / "evidence" / "p7_pilot"
ORIGIN = "http://localhost:5173"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def serve(app, port: int) -> tuple[uvicorn.Server, threading.Thread]:
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 30
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("the control plane did not start")
    return server, thread


class Console:
    """What the browser console does: register, log in, read devices, approve, spend."""

    def __init__(self, base: str) -> None:
        self.base = base
        self.client = httpx.Client(
            base_url=base, timeout=20, trust_env=False, headers={"Connection": "close", "Origin": ORIGIN}
        )
        self.csrf = ""

    def call(self, method: str, path: str, **kwargs):
        headers = dict(kwargs.pop("headers", {}))
        if method != "GET" and self.csrf:
            headers["x-rf-csrf"] = self.csrf
        response = self.client.request(method, path, headers=headers, **kwargs)
        return response

    def signup(self, email: str, password: str) -> dict:
        self.call("POST", "/v1/auth/register", json={"email": email, "password": password})
        payload = self.call("POST", "/v1/auth/login", json={"email": email, "password": password}).json()
        self.csrf = payload["csrfToken"]
        return payload


def pair_device(console: Console, workspace_id: str, name: str) -> dict:
    private, public = new_device_keypair()
    started = console.call("POST", "/v1/devices/pairing", json={"workspaceId": workspace_id, "name": name, "publicKey": public})
    started.raise_for_status()
    code = started.json()["code"]
    completed = console.call("POST", "/v1/devices/pairing/complete", json={"code": code, "workspaceId": workspace_id})
    completed.raise_for_status()
    device = completed.json()
    approved = console.call("POST", f"/v1/devices/{device['deviceId']}/approve?workspaceId={workspace_id}")
    approved.raise_for_status()
    return {"deviceId": device["deviceId"], "privateKey": private, "publicKey": public, "name": name, "approveStatus": approved.status_code}


async def device_session(port: int, device: dict, seen: dict) -> None:
    url = f"ws://127.0.0.1:{port}/v1/devices/ws"
    async with websockets.connect(url, open_timeout=20) as socket_:
        nonce = base64.b16encode(__import__("os").urandom(8)).decode("ascii")
        hello = hello_for(device["deviceId"], device["privateKey"], nonce=nonce)
        await socket_.send(json.dumps(hello))
        seen["hello"] = json.loads(await asyncio.wait_for(socket_.recv(), 20))
        await socket_.send(json.dumps({"type": "offers"}))
        seen["offers"] = json.loads(await asyncio.wait_for(socket_.recv(), 20))
        await socket_.send(
            json.dumps(
                {
                    "type": "events",
                    "events": [
                        {"kind": "pilot.step", "payload": {"device": device["name"], "api_key": "sk-pilot-should-be-redacted"}},
                    ],
                }
            )
        )
        seen["stored"] = json.loads(await asyncio.wait_for(socket_.recv(), 20))
        await socket_.send(json.dumps({"type": "ack", "seq": seen["stored"].get("latestSeq", 1)}))
        seen["acked"] = json.loads(await asyncio.wait_for(socket_.recv(), 20))


def run() -> dict:
    if WORK.exists():
        import shutil

        shutil.rmtree(WORK)
    WORK.mkdir(parents=True, exist_ok=True)
    report: dict = {"ok": True, "numbers": {}, "checks": {}, "notes": []}
    checks = report["checks"]
    try:
        root = WORK / "pgsrv"
        pg.ensure_postgres(root)
        url = pg.sqlalchemy_url(root)
        migrate(url)
        settings = Settings(
            database_url=url,
            master_key=base64.b64decode(generate_master_key()),
            allowed_origins=(ORIGIN,),
            rate_limit_per_minute=10_000,
            object_store_dir=WORK / "objects",
            data_dir=WORK / "data",
        )
        app = create_app(settings)
        port = free_port()
        server, _thread = serve(app, port)
        try:
            base = f"http://127.0.0.1:{port}"
            owner = Console(base)
            session = owner.signup("pilot-owner@example.com", "correct horse battery")
            workspace_id = session["workspaces"][0]["workspaceId"]
            checks["consoleSignIn"] = bool(session.get("csrfToken"))

            first = pair_device(owner, workspace_id, "laptop-a")
            second = pair_device(owner, workspace_id, "desktop-b")
            checks["twoDevicesPaired"] = first["approveStatus"] == 200 and second["approveStatus"] == 200
            report["numbers"]["devices"] = 2

            listed = owner.call("GET", f"/v1/devices?workspaceId={workspace_id}").json()
            approved = [item for item in listed["devices"] if item["state"] == "approved"]
            checks["consoleListsBothDevices"] = len(approved) == 2

            offers = {}
            for device in (first, second):
                created = owner.call(
                    "POST",
                    "/v1/sync/offers",
                    json={
                        "workspaceId": workspace_id,
                        "deviceId": device["deviceId"],
                        "title": f"pilot task for {device['name']}",
                        "payload": {"steps": ["plan", "experiment", "report"]},
                    },
                )
                created.raise_for_status()
                offers[device["deviceId"]] = created.json()["offerId"]

            seen_first: dict = {}
            seen_second: dict = {}
            async def both() -> None:
                await asyncio.gather(
                    device_session(port, first, seen_first),
                    device_session(port, second, seen_second),
                )

            asyncio.run(both())
            checks["deviceAHandshake"] = seen_first["hello"].get("type") == "ready"
            offered_first = {item["offerId"] for item in seen_first["offers"].get("offers", [])}
            offered_second = {item["offerId"] for item in seen_second["offers"].get("offers", [])}
            checks["eachDeviceSeesOnlyItsOwnOffer"] = (
                offered_first == {offers[first["deviceId"]]} and offered_second == {offers[second["deviceId"]]}
            )
            checks["eventsAcked"] = seen_first["stored"].get("latestSeq", 0) >= 1 and seen_first["acked"].get("ackedSeq", 0) >= 1
            report["numbers"]["offersEach"] = len(offered_first)
            report["numbers"]["offersPerDevice"] = {"first": len(offered_first), "second": len(offered_second)}

            from sqlalchemy import text

            from runtime.cloud.store import Database

            database = Database(url, pool_size=1, max_overflow=1)
            try:
                with database.read() as connection:
                    rows = connection.execute(text("SELECT payload FROM event_envelope ORDER BY id")).fetchall()
                payloads = [json.dumps(row[0]) for row in rows]
                checks["credentialsRedactedBeforeStorage"] = bool(payloads) and all("sk-pilot" not in item for item in payloads)
                report["numbers"]["storedEvents"] = len(payloads)
            finally:
                database.close()

            decided = owner.call(
                "POST",
                f"/v1/sync/offers/{offers[first['deviceId']]}/decision",
                json={"workspaceId": workspace_id, "deviceId": first["deviceId"], "approved": True},
            )
            checks["offerDecisionAccepted"] = decided.status_code == 200

            file_bytes = b"pilot artifact: mean = 0.5\n"
            upload = owner.call(
                "POST",
                "/v1/sync/files",
                json={
                    "workspaceId": workspace_id,
                    "deviceId": first["deviceId"],
                    "path": "reports/pilot.md",
                    "selected": True,
                    "contentType": "text/markdown",
                    "content": base64.b64encode(file_bytes).decode("ascii"),
                },
            )
            checks["encryptedUploadAccepted"] = upload.status_code == 200
            stored_path = WORK / "objects"
            on_disk = b"".join(path.read_bytes() for path in stored_path.rglob("*") if path.is_file())
            checks["plaintextNotOnDisk"] = file_bytes.strip() not in on_disk

            usage = owner.call("GET", f"/v1/gateway/usage?workspaceId={workspace_id}").json()
            checks["consoleShowsBudget"] = "budget" in usage
            report["notes"].append("two logical devices ran on this single machine; a second physical PC was not available")
        finally:
            server.should_exit = True
            time.sleep(0.4)
    except Exception as error:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        report["ok"] = False
        report["error"] = f"{type(error).__name__}: {error}"
    finally:
        pg.cleanup()

    if not all(checks.values()):
        report["ok"] = False
    (ROOT / "evidence" / "p7_pilot.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    result = run()
    print(json.dumps({"ok": result["ok"], "checks": result["checks"], "error": result.get("error")}, ensure_ascii=False))
    raise SystemExit(0 if result["ok"] else 1)
