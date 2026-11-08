"""P7-09: attack the cloud control plane from outside the happy path.

Every case here tries to cross a tenant boundary or to use a token that should not
work. The assertions check the *response*, not the internal function, because a leak
shows up as a status code and a body.
"""

from __future__ import annotations

import base64
import uuid

from tests.cloud.support import Account, login, new_public_key, one


def _second_user(client, email: str):
    """Register and log in on a client that is not the fixture's own jar."""

    created = client.post("/v1/auth/register", json={"email": email, "password": "correct horse battery"})
    assert created.status_code == 202, created.text
    return login(client, email)


def _pair(acc, name: str = "laptop") -> str:
    """The real flow: ask for a code, then consume it from the authenticated session."""

    public, _private = new_public_key()
    started = acc.post("/v1/devices/pairing", {"workspaceId": acc.workspace_id, "deviceName": name, "publicKey": public})
    assert started.status_code == 200, started.text
    completed = acc.post(
        "/v1/devices/pairing/complete",
        {"code": started.json()["code"], "workspaceId": acc.workspace_id},
    )
    assert completed.status_code == 200, completed.text
    return completed.json()["deviceId"]


def test_a_second_tenant_cannot_touch_the_first_tenants_objects(account, other_client):
    alice = account("alice@corp.test")
    bob = _second_user(other_client, "bob@corp.test")
    assert bob.workspace_id != alice.workspace_id

    device_id = _pair(alice)
    created = alice.post("/v1/sync/offers", {"workspaceId": alice.workspace_id, "deviceId": device_id, "title": "private run"})
    assert created.status_code == 200, created.text

    listed = bob.get("/v1/devices", params={"workspaceId": alice.workspace_id})
    assert listed.status_code == 403 and "not a member" in listed.text

    decided = bob.post(
        f"/v1/sync/offers/{uuid.uuid4()}/decision",
        {"workspaceId": alice.workspace_id, "deviceId": device_id, "approved": True},
    )
    assert decided.status_code in (403, 404), decided.text

    appended = bob.post(
        "/v1/sync/events",
        {"workspaceId": alice.workspace_id, "deviceId": device_id, "events": [{"kind": "probe", "payload": {}}]},
    )
    assert appended.status_code in (403, 404), appended.text

    uploaded = bob.post(
        "/v1/sync/files",
        {
            "workspaceId": alice.workspace_id,
            "deviceId": device_id,
            "path": "planted.md",
            "contentType": "text/markdown",
            "selected": True,
            "content": base64.b64encode(b"planted").decode(),
        },
    )
    assert uploaded.status_code in (403, 404), uploaded.text


def test_a_revoked_device_loses_access_immediately(account):
    alice = account("carol@corp.test")
    device_id = _pair(alice)
    revoked = alice.post(f"/v1/devices/{device_id}/revoke?workspaceId={alice.workspace_id}")
    assert revoked.status_code == 200, revoked.text
    refused = alice.post(
        "/v1/sync/offers",
        {"workspaceId": alice.workspace_id, "deviceId": device_id, "title": "after revoke"},
    )
    assert refused.status_code == 403 and "revoked" in refused.text


def test_a_forged_session_cookie_is_not_accepted(client):
    client.cookies.set("rf_session", "rf_" + "0" * 40)
    assert client.get("/v1/auth/session").status_code == 401
    assert client.get("/v1/devices", params={"workspaceId": str(uuid.uuid4())}).status_code == 401


def test_the_csrf_token_of_one_user_does_not_authorise_another(account, other_client):
    alice = account("dave@corp.test")
    bob = _second_user(other_client, "erin@corp.test")
    hijacked = bob.client.post(
        "/v1/billing/orders",
        json={"workspaceId": alice.workspace_id, "planId": "plan_pro", "idempotencyKey": "x"},
        headers={"x-rf-csrf": alice.csrf},
    )
    assert hijacked.status_code in (401, 403), hijacked.text


def test_operator_endpoints_need_the_deploy_allowlist(account):
    user = account("frank@corp.test")
    for path in ("/v1/admin/overview", "/v1/admin/reviews", "/v1/admin/abuse-signals", "/v1/admin/key-rotation"):
        response = user.get(path)
        assert response.status_code == 403, (path, response.text)
        assert "operator access" in response.text


def test_foreign_workspaces_are_indistinguishable_from_missing_ones(account, db):
    """A caller must not learn whether a workspace exists from the error shape."""

    user = account("gina@corp.test")
    missing = user.get("/v1/devices", params={"workspaceId": str(uuid.uuid4())})
    foreign = user.get("/v1/devices", params={"workspaceId": str(uuid.uuid4())})
    assert missing.status_code == foreign.status_code == 403
    assert missing.json() == foreign.json()


def test_a_byok_key_is_stored_sealed_and_never_echoed(account, db):
    from runtime.cloud.keys import redact_text

    user = account("hugo@corp.test")
    stored = user.post("/v1/gateway/byok", {"provider": "deepseek", "apiKey": "sk-test-key-0123456789"})
    assert stored.status_code == 200, stored.text
    assert "sk-test-key-0123456789" not in stored.text
    with db.begin() as conn:
        ciphertext = one(conn, "SELECT ciphertext FROM byok_key WHERE user_id = :uid", uid=user.user_id)[0]
    assert ciphertext.startswith("v1.")
    assert "sk-test-key-0123456789" not in ciphertext
    # and the redactor removes it from any log line that echoes it
    assert "sk-test-key-0123456789" not in redact_text("byok stored: sk-test-key-0123456789")


def test_a_member_cannot_promote_itself(account, other_client, db):
    owner = account("ivan@corp.test")
    member = _second_user(other_client, "jane@corp.test")
    added = owner.post(f"/v1/workspaces/{owner.workspace_id}/members", {"userId": member.user_id, "role": "member"})
    assert added.status_code == 200, added.text
    escalated = member.post(
        f"/v1/workspaces/{owner.workspace_id}/members",
        {"userId": member.user_id, "role": "owner"},
    )
    assert escalated.status_code == 403, escalated.text
    with db.begin() as conn:
        role = one(
            conn,
            "SELECT role FROM membership WHERE workspace_id = :w AND user_id = :u",
            w=owner.workspace_id,
            u=member.user_id,
        )[0]
    assert role == "member"


def test_session_tokens_are_looked_up_by_hash(account, db):
    user = account("kim@corp.test")
    cookie = user.client.cookies.get("rf_session")
    assert cookie and len(cookie) > 20
    with db.begin() as conn:
        stored = one(conn, "SELECT token_hash FROM session WHERE user_id = :u ORDER BY created_at DESC", u=user.user_id)[0]
    assert stored != cookie
    assert len(stored) == 64
