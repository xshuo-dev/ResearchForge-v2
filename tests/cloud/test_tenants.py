"""Workspace membership and tenant isolation (P5-05)."""

from __future__ import annotations

import uuid

from tests.cloud.support import one


def _activated(client, email: str, password: str = "correct horse battery") -> dict:
    """Register and log in on an existing client, returning the profile."""

    created = client.post("/v1/auth/register", json={"email": email, "password": password})
    assert created.status_code == 202, created.text
    logged = client.post("/v1/auth/login", json={"email": email, "password": password})
    assert logged.status_code == 200, logged.text
    body = logged.json()
    return {
        "client": client,
        "email": email,
        "password": password,
        "user_id": body["userId"],
        "workspace_id": body["workspaces"][0]["workspaceId"],
        "csrf": body["csrfToken"],
    }


def test_owner_can_add_a_member(client, other_client, account):
    owner = account()
    guest = _activated(other_client, f"guest-{uuid.uuid4().hex[:8]}@example.test")

    response = owner.post(
        f"/v1/workspaces/{owner.workspace_id}/members",
        {"userId": guest["user_id"], "role": "member"},
    )
    assert response.status_code == 200
    listed = other_client.get("/v1/workspaces")
    ids = {item["workspaceId"] for item in listed.json()["workspaces"]}
    assert owner.workspace_id in ids


def test_member_cannot_administer_the_workspace(client, other_client, account):
    owner = account()
    guest = _activated(other_client, f"member-{uuid.uuid4().hex[:8]}@example.test")
    owner.post(
        f"/v1/workspaces/{owner.workspace_id}/members",
        {"userId": guest["user_id"], "role": "member"},
    )
    denied = other_client.post(
        f"/v1/workspaces/{owner.workspace_id}/members",
        json={"userId": guest["user_id"], "role": "owner"},
        headers={"x-rf-csrf": guest["csrf"]},
    )
    assert denied.status_code == 403
    # A member also cannot change the workspace budget.
    budget = other_client.post(
        "/v1/gateway/budget",
        json={"workspaceId": owner.workspace_id, "monthlyMicroUsd": 1000},
        headers={"x-rf-csrf": guest["csrf"]},
    )
    assert budget.status_code == 403


def test_non_member_sees_nothing(client, other_client, account):
    owner = account()
    _activated(other_client, f"outsider-{uuid.uuid4().hex[:8]}@example.test")
    response = other_client.get(f"/v1/devices?workspaceId={owner.workspace_id}")
    assert response.status_code == 403
    assert response.json()["error"]["message"] == "not a member of this workspace"


def test_unknown_workspace_id_is_refused(client, account):
    account()
    response = client.get(f"/v1/devices?workspaceId={uuid.uuid4()}")
    assert response.status_code == 403


def test_add_member_rejects_unknown_user(client, account):
    owner = account()
    response = owner.post(
        f"/v1/workspaces/{owner.workspace_id}/members",
        {"userId": str(uuid.uuid4()), "role": "member"},
    )
    assert response.status_code in (400, 404)


def test_add_member_rejects_invalid_role(client, db, account):
    owner = account()
    with db.read() as conn:
        guest_id = str(one(conn, "SELECT id FROM app_user LIMIT 1")[0])
    response = owner.post(
        f"/v1/workspaces/{owner.workspace_id}/members",
        {"userId": guest_id, "role": "superuser"},
    )
    assert response.status_code in (400, 409)
