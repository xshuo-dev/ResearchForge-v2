"""Remote task offers, event replay, acks and selective file sync (P5-10..P5-13)."""

from __future__ import annotations

import base64
import datetime
import uuid

import pytest
from sqlalchemy import text as sql_text

from tests.cloud.support import fingerprint_of, new_public_key, one


def _device(account, *, name: str = "Desk") -> dict:
    acc = account()
    private_key, public_key = new_device_keypair = new_public_key()
    started = acc.post(
        "/v1/devices/pairing",
        {"workspaceId": acc.workspace_id, "deviceName": name, "publicKey": public_key},
    )
    assert started.status_code == 200, started.text
    done = acc.post(
        "/v1/devices/pairing/complete",
        {"code": started.json()["code"], "workspaceId": acc.workspace_id},
    )
    assert done.status_code == 200, done.text
    return {"account": acc, "device": done.json(), "public_key": public_key, "private_key": private_key}


def test_offer_requires_device_approval(account, db):
    paired = _device(account)
    acc, device_id = paired["account"], paired["device"]["deviceId"]

    offered = acc.post(
        "/v1/sync/offers",
        {
            "workspaceId": acc.workspace_id,
            "deviceId": device_id,
            "title": "Run the experiment",
            "payload": {"task": "experiment", "api_key": "should-be-redacted"},
        },
    )
    assert offered.status_code == 200, offered.text
    offer = offered.json()
    assert offer["state"] == "offered"
    assert offer["title"] == "Run the experiment"

    pending = acc.get("/v1/sync/offers", params={"workspaceId": acc.workspace_id, "deviceId": device_id})
    assert pending.status_code == 200
    assert [item["offerId"] for item in pending.json()["offers"]] == [offer["offerId"]]

    approved = acc.post(
        f"/v1/sync/offers/{offer['offerId']}/decision",
        {"workspaceId": acc.workspace_id, "deviceId": device_id, "approved": True},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["state"] == "approved"

    again = acc.post(
        f"/v1/sync/offers/{offer['offerId']}/decision",
        {"workspaceId": acc.workspace_id, "deviceId": device_id, "approved": False},
    )
    assert again.status_code == 409


def test_offer_can_be_rejected(account):
    paired = _device(account)
    acc, device_id = paired["account"], paired["device"]["deviceId"]
    offer = acc.post(
        "/v1/sync/offers",
        {"workspaceId": acc.workspace_id, "deviceId": device_id, "title": "Nope", "payload": {}},
    ).json()
    rejected = acc.post(
        f"/v1/sync/offers/{offer['offerId']}/decision",
        {"workspaceId": acc.workspace_id, "deviceId": device_id, "approved": False},
    )
    assert rejected.status_code == 200
    assert rejected.json()["state"] == "rejected"


def test_expired_offer_is_refused(account, db):
    paired = _device(account)
    acc, device_id = paired["account"], paired["device"]["deviceId"]
    offer = acc.post(
        "/v1/sync/offers",
        {"workspaceId": acc.workspace_id, "deviceId": device_id, "title": "Late", "payload": {}},
    ).json()
    with db.begin() as conn:
        conn.execute(sql_text("UPDATE task_offer SET expires_at = now() - interval '1 minute'"))
    response = acc.post(
        f"/v1/sync/offers/{offer['offerId']}/decision",
        {"workspaceId": acc.workspace_id, "deviceId": device_id, "approved": True},
    )
    assert response.status_code == 410


def test_events_get_monotonic_sequence_and_are_redacted(account):
    paired = _device(account)
    acc, device_id = paired["account"], paired["device"]["deviceId"]
    response = acc.post(
        "/v1/sync/events",
        {
            "workspaceId": acc.workspace_id,
            "deviceId": device_id,
            "events": [
                {"kind": "tool.started", "payload": {"tool": "python", "api_key": "sk-secret"}},
                {"kind": "tool.finished", "payload": {"tool": "python", "authorization": "Bearer xyz"}},
                {"kind": "task.completed", "payload": {"ok": True}},
            ],
        },
    )
    assert response.status_code == 200, response.text
    events = response.json()["events"]
    assert [item["seq"] for item in events] == [1, 2, 3]
    assert events[0]["payload"]["api_key"] == "<redacted>"
    assert events[1]["payload"]["authorization"] == "<redacted>"

    replay = acc.get(
        "/v1/sync/events",
        params={"workspaceId": acc.workspace_id, "deviceId": device_id, "sinceSeq": 0},
    )
    assert replay.status_code == 200
    body = replay.json()
    assert body["ackedSeq"] == 0
    assert body["latestSeq"] == 3
    assert [item["seq"] for item in body["events"]] == [1, 2, 3]

    acked = acc.post(
        "/v1/sync/ack",
        {"workspaceId": acc.workspace_id, "deviceId": device_id, "seq": 2},
    )
    assert acked.json() == {"ackedSeq": 2}

    after = acc.get(
        "/v1/sync/events",
        params={"workspaceId": acc.workspace_id, "deviceId": device_id, "sinceSeq": 0},
    ).json()
    assert [item["seq"] for item in after["events"]] == [3]
    assert after["ackedSeq"] == 2

    # Acks never go backwards.
    backwards = acc.post(
        "/v1/sync/ack",
        {"workspaceId": acc.workspace_id, "deviceId": device_id, "seq": 1},
    )
    assert backwards.json() == {"ackedSeq": 2}


def test_sync_is_refused_after_revocation(account):
    paired = _device(account)
    acc, device_id = paired["account"], paired["device"]["deviceId"]
    acc.post(f"/v1/devices/{device_id}/revoke?workspaceId={acc.workspace_id}")
    response = acc.post(
        "/v1/sync/events",
        {"workspaceId": acc.workspace_id, "deviceId": device_id, "events": [{"kind": "x"}]},
    )
    assert response.status_code == 403


def test_upload_requires_explicit_selection(account):
    paired = _device(account)
    acc, device_id = paired["account"], paired["device"]["deviceId"]
    content = base64.b64encode(b"hello").decode()
    response = acc.post(
        "/v1/sync/files",
        {
            "workspaceId": acc.workspace_id,
            "deviceId": device_id,
            "path": "results/report.md",
            "content": content,
            "contentType": "text/markdown",
            "selected": False,
        },
    )
    assert response.status_code == 403
    assert "not explicitly selected" in response.json()["error"]["message"]


def test_upload_then_download_round_trips(account, db):
    paired = _device(account)
    acc, device_id = paired["account"], paired["device"]["deviceId"]
    payload = b"# results\n\nmean = 0.5\n"
    uploaded = acc.post(
        "/v1/sync/files",
        {
            "workspaceId": acc.workspace_id,
            "deviceId": device_id,
            "path": "results/report.md",
            "content": base64.b64encode(payload).decode(),
            "contentType": "text/markdown",
            "selected": True,
        },
    )
    assert uploaded.status_code == 200, uploaded.text
    meta = uploaded.json()
    assert meta["bytes"] == len(payload)
    assert meta["path"] == "results/report.md"

    # The object is sealed at rest: the raw bytes cannot be read off disk.
    with db.read() as conn:
        key = one(conn, "SELECT object_key FROM sync_file WHERE id = :i", i=meta["fileId"])[0]
    stored = (acc.client.app.state.settings.object_store_dir / acc.workspace_id / key).read_bytes()
    assert b"mean = 0.5" not in stored

    downloaded = acc.get(f"/v1/sync/files/{meta['fileId']}?workspaceId={acc.workspace_id}")
    assert downloaded.status_code == 200
    assert downloaded.content == payload
    assert downloaded.headers["x-rf-sha256"] == meta["sha256"]


def test_upload_rejects_bad_relative_paths(account):
    paired = _device(account)
    acc, device_id = paired["account"], paired["device"]["deviceId"]
    for path in ("../escape.md", "/abs.md", "C:/windows.md"):
        response = acc.post(
            "/v1/sync/files",
            {
                "workspaceId": acc.workspace_id,
                "deviceId": device_id,
                "path": path,
                "content": base64.b64encode(b"x").decode(),
                "contentType": "text/markdown",
                "selected": True,
            },
        )
        assert response.status_code == 403, (path, response.text)


def test_upload_rejects_disallowed_type_and_oversize(account):
    paired = _device(account)
    acc, device_id = paired["account"], paired["device"]["deviceId"]
    bad_type = acc.post(
        "/v1/sync/files",
        {
            "workspaceId": acc.workspace_id,
            "deviceId": device_id,
            "path": "x.bin",
            "content": base64.b64encode(b"x").decode(),
            "contentType": "application/x-msdownload",
            "selected": True,
        },
    )
    assert bad_type.status_code == 415

    big = acc.post(
        "/v1/sync/files",
        {
            "workspaceId": acc.workspace_id,
            "deviceId": device_id,
            "path": "big.txt",
            "content": base64.b64encode(b"a" * 2_000_000).decode(),
            "contentType": "text/plain",
            "selected": True,
        },
    )
    assert big.status_code == 413


def test_download_of_another_workspace_file_is_refused(account, other_client):
    paired_one = _device(account)
    acc = paired_one["account"]

    other_client.post(
        "/v1/auth/register", json={"email": f"s-{uuid.uuid4().hex[:8]}@example.test", "password": "correct horse"}
    )
    email = f"spy-{uuid.uuid4().hex[:8]}@example.test"
    other_client.post("/v1/auth/register", json={"email": email, "password": "correct horse"})
    spy_login = other_client.post("/v1/auth/login", json={"email": email, "password": "correct horse"}).json()
    spy_workspace = spy_login["workspaces"][0]["workspaceId"]

    uploaded = acc.post(
        "/v1/sync/files",
        {
            "workspaceId": acc.workspace_id,
            "deviceId": paired_one["device"]["deviceId"],
            "path": "notes.md",
            "content": base64.b64encode(b"secret").decode(),
            "contentType": "text/markdown",
            "selected": True,
        },
    )
    file_id = uploaded.json()["fileId"]

    stolen = other_client.get(f"/v1/sync/files/{file_id}?workspaceId={spy_workspace}")
    assert stolen.status_code == 404
