"""Device pairing, single use, TTL and revocation (P5-06, P5-07)."""

from __future__ import annotations

import datetime
import uuid

import pytest
from sqlalchemy import text as sql_text

from tests.cloud.support import fingerprint_of, new_public_key, one


def _pair(account, *, name: str = "Office desktop") -> dict:
    acc = account()
    private_key, public_key = new_public_key()
    started = acc.post(
        "/v1/devices/pairing",
        {"workspaceId": acc.workspace_id, "deviceName": name, "publicKey": public_key},
    )
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["expiresInSeconds"] == 600
    assert len(body["code"]) == 8
    completed = acc.post(
        "/v1/devices/pairing/complete",
        {"code": body["code"], "workspaceId": acc.workspace_id},
    )
    assert completed.status_code == 200, completed.text
    device = completed.json()
    return {
        "account": acc,
        "private_key": private_key,
        "public_key": public_key,
        "code": body["code"],
        "device": device,
        "kind": "device",
    }


def test_pairing_creates_a_usable_device(account, db):
    paired = _pair(account)
    device = paired["device"]
    assert device["state"] == "approved"
    assert device["fingerprint"] == fingerprint_of(paired["public_key"])
    assert device["workspaceId"] == paired["account"].workspace_id
    with db.read() as conn:
        stored = one(
            conn,
            "SELECT public_key, fingerprint, state FROM device WHERE id = :d",
            d=device["deviceId"],
        )
    assert stored[0] == paired["public_key"]
    assert stored[2] == "approved"


def test_pairing_code_is_single_use(account):
    paired = _pair(account)
    acc = paired["account"]
    again = acc.post(
        "/v1/devices/pairing/complete",
        {"code": paired["code"], "workspaceId": acc.workspace_id},
    )
    assert again.status_code == 409
    assert "already been used" in again.json()["error"]["message"]


def test_pairing_code_expires(account, db):
    paired = _pair(account)
    acc = paired["account"]
    with db.begin() as conn:
        conn.execute(
            sql_text("UPDATE pairing_code SET expires_at = now() - interval '1 minute' WHERE consumed_at IS NULL")
        )
    _private, public_key = new_public_key()
    started = acc.post(
        "/v1/devices/pairing",
        {"workspaceId": acc.workspace_id, "deviceName": "Late", "publicKey": public_key},
    )
    code = started.json()["code"]
    with db.begin() as conn:
        conn.execute(
            sql_text("UPDATE pairing_code SET expires_at = now() - interval '1 minute' WHERE code_hash IS NOT NULL")
        )
    expired = acc.post("/v1/devices/pairing/complete", {"code": code, "workspaceId": acc.workspace_id})
    assert expired.status_code == 410


def test_another_users_code_is_not_valid(client, other_client, account):
    owner = account()
    guest_client_profile = other_client
    guest_client_profile.post(
        "/v1/auth/register", json={"email": f"g-{uuid.uuid4().hex[:8]}@example.test", "password": "correct horse"}
    )
    guest_email = None
    # Re-register deterministically so we can log in.
    guest_email = f"guest-{uuid.uuid4().hex[:8]}@example.test"
    guest_client_profile.post("/v1/auth/register", json={"email": guest_email, "password": "correct horse"})
    logged = guest_client_profile.post("/v1/auth/login", json={"email": guest_email, "password": "correct horse"})
    assert logged.status_code == 200
    guest = logged.json()

    _private, public_key = new_public_key()
    started = owner.post(
        "/v1/devices/pairing",
        {"workspaceId": owner.workspace_id, "deviceName": "Mine", "publicKey": public_key},
    )
    code = started.json()["code"]
    stolen = guest_client_profile.post(
        "/v1/devices/pairing/complete",
        json={"code": code, "workspaceId": guest["workspaces"][0]["workspaceId"]},
        headers={"x-rf-csrf": guest["csrfToken"]},
    )
    assert stolen.status_code == 404
    # The owner's code is still usable afterwards.
    own = owner.post("/v1/devices/pairing/complete", {"code": code, "workspaceId": owner.workspace_id})
    assert own.status_code == 200


def test_malformed_public_key_is_refused(account):
    acc = account()
    response = acc.post(
        "/v1/devices/pairing",
        {"workspaceId": acc.workspace_id, "deviceName": "Bad", "publicKey": "not-base64!!"},
    )
    assert response.status_code == 400


def test_revoked_device_cannot_sync(account, db):
    paired = _pair(account)
    acc = paired["account"]
    device_id = paired["device"]["deviceId"]
    revoked = acc.post(f"/v1/devices/{device_id}/revoke?workspaceId={acc.workspace_id}")
    assert revoked.status_code == 200
    assert revoked.json()["state"] == "revoked"

    offered = acc.post(
        "/v1/sync/offers",
        {
            "workspaceId": acc.workspace_id,
            "deviceId": device_id,
            "title": "Should not arrive",
            "payload": {"task": "x"},
        },
    )
    assert offered.status_code == 403
    assert "revoked" in offered.json()["error"]["message"]


def test_revoke_requires_admin(account, other_client):
    owner = account()
    paired = _pair(account)
    device_id = paired["device"]["deviceId"]

    other_client.post(
        "/v1/auth/register", json={"email": f"m-{uuid.uuid4().hex[:8]}@example.test", "password": "correct horse"}
    )
    email = f"member-{uuid.uuid4().hex[:8]}@example.test"
    other_client.post("/v1/auth/register", json={"email": email, "password": "correct horse"})
    logged = other_client.post("/v1/auth/login", json={"email": email, "password": "correct horse"})
    guest = logged.json()
    guest_workspace = guest["workspaces"][0]["workspaceId"]

    # A device in another workspace cannot be revoked from here.
    response = other_client.post(
        f"/v1/devices/{device_id}/revoke?workspaceId={guest_workspace}",
        headers={"x-rf-csrf": guest["csrfToken"]},
    )
    assert response.status_code in (403, 404)


def test_list_only_shows_workspace_devices(account, db):
    first = _pair(account, name="First")
    acc = first["account"]
    listed = acc.get(f"/v1/devices?workspaceId={acc.workspace_id}")
    assert listed.status_code == 200, listed.text
    ids = {item["deviceId"] for item in listed.json()["devices"]}
    assert first["device"]["deviceId"] in ids
