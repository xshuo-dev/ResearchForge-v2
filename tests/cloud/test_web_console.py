"""Web console surface: the browser build and the endpoints it calls (P5-09).

A browser cannot be driven from this harness, so the test does the next best
thing: build the real bundle, assert the console path exists in it, and then call
the exact same endpoints the console calls against a live server.
"""

from __future__ import annotations

import json
import pathlib
import socket
import threading
import time

import pytest

from tests.cloud.support import new_public_key
from runtime.cloud.app import create_app

WEB_DIST = pathlib.Path(__file__).resolve().parents[2] / "apps" / "web" / "dist"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture()
def live_server(settings):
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


def test_web_bundle_contains_the_cloud_console():
    index = WEB_DIST / "index.html"
    bundle = WEB_DIST / "app.js"
    if not index.is_file():
        pytest.skip("apps/web/dist is not built; run node apps/web/scripts/build.mjs")

    html = index.read_text(encoding="utf-8")
    assert "/cloud" not in html  # routing happens client-side; the shell stays static
    script = bundle.read_text(encoding="utf-8", errors="replace")
    for endpoint in (
        "/v1/auth/session",
        "/v1/auth/login",
        "/v1/devices",
        "/v1/gateway/usage",
        "/v1/workspaces",
    ):
        assert endpoint in script, f"{endpoint} is missing from the built console"


def test_console_flow_against_a_live_server(live_server):
    import httpx

    email = f"console-{int(time.time() * 1000)}@example.test"
    password = "correct horse battery"
    with httpx.Client(base_url=live_server, timeout=20, headers={"Connection": "close"}, trust_env=False) as browser:
        assert browser.post("/v1/auth/register", json={"email": email, "password": password}).status_code == 202
        login = browser.post("/v1/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200, login.text
        session = login.json()
        csrf = {"x-rf-csrf": session["csrfToken"]}

        # What CloudConsole calls on mount.
        current = browser.get("/v1/auth/session")
        assert current.status_code == 200
        body = current.json()
        assert body["userId"] == session["userId"]
        assert body["email"] == email or body.get("user", {}).get("email") == email
        workspaces = browser.get("/v1/workspaces").json()["workspaces"]
        assert workspaces and workspaces[0]["role"] == "owner"
        workspace_id = workspaces[0]["workspaceId"]

        devices = browser.get("/v1/devices", params={"workspaceId": workspace_id}).json()["devices"]
        assert devices == []

        # A desktop would register a key and ask for a code; the console approves it.
        private_key, public_key = new_public_key()
        started = browser.post(
            "/v1/devices/pairing",
            headers=csrf,
            json={"workspaceId": workspace_id, "deviceName": "Lab workstation", "publicKey": public_key},
        )
        assert started.status_code == 200, started.text
        assert len(started.json()["code"]) == 8

        budget = browser.get("/v1/gateway/usage", params={"workspaceId": workspace_id}).json()["budget"]
        assert budget["monthlyMicroUsd"] == 0
        assert budget["requests"] == 0

        logout = browser.post("/v1/auth/logout", headers=csrf)
        assert logout.status_code == 200
        assert browser.get("/v1/auth/session").status_code == 401


def test_console_cannot_read_another_tenants_devices(live_server):
    import httpx

    stamp = int(time.time() * 1000)
    with httpx.Client(base_url=live_server, timeout=20, headers={"Connection": "close"}, trust_env=False) as first, httpx.Client(
        base_url=live_server, timeout=20, headers={"Connection": "close"}, trust_env=False
    ) as second:
        for client, suffix in ((first, "a"), (second, "b")):
            email = f"tenant-{suffix}-{stamp}@example.test"
            client.post("/v1/auth/register", json={"email": email, "password": "correct horse battery"})
            client.post("/v1/auth/login", json={"email": email, "password": "correct horse battery"})
        owned = first.get("/v1/workspaces").json()["workspaces"][0]["workspaceId"]
        stolen = second.get("/v1/devices", params={"workspaceId": owned})
        assert stolen.status_code == 403
        assert "not a member" in stolen.json()["error"]["message"]


def test_console_budget_payload_matches_the_ts_contract(live_server):
    """The React view reads these exact keys; a rename would silently blank the panel."""

    import httpx

    stamp = int(time.time() * 1000)
    with httpx.Client(base_url=live_server, timeout=20, headers={"Connection": "close"}, trust_env=False) as browser:
        email = f"budget-{stamp}@example.test"
        browser.post("/v1/auth/register", json={"email": email, "password": "correct horse battery"})
        login = browser.post("/v1/auth/login", json={"email": email, "password": "correct horse battery"}).json()
        csrf = {"x-rf-csrf": login["csrfToken"]}
        workspace_id = login["workspaces"][0]["workspaceId"]
        browser.post("/v1/gateway/budget", headers=csrf, json={"workspaceId": workspace_id, "monthlyMicroUsd": 250_000})
        body = browser.get("/v1/gateway/usage", params={"workspaceId": workspace_id}).json()
        assert set(body["budget"]) >= {
            "monthlyMicroUsd",
            "reservedMicroUsd",
            "spentMicroUsd",
            "remainingMicroUsd",
            "requests",
            "exhausted",
        }
        assert json.dumps(body["budget"])  # JSON-safe
