"""Model gateway: rate limits, BYOK storage, budgets and usage accounting (P5-14, P5-15)."""

from __future__ import annotations

import uuid

import pytest

from tests.cloud.support import one


def _admit(acc, *, model: str = "deepseek-v4.1-flash", estimate: int = 0, request_id: str | None = None):
    return acc.post(
        "/v1/gateway/admit",
        {
            "workspaceId": acc.workspace_id,
            "model": model,
            "requestId": request_id or uuid.uuid4().hex,
            "estimateMicroUsd": estimate,
        },
    )


def test_admit_maps_the_model_and_reports_unknown_pricing(account):
    response = _admit(account())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["model"] == "deepseek-flash"
    # No invented prices: the upstream has no mapping for this model.
    assert body["pricing"] == {"prompt": None, "completion": None}
    assert body["reservedMicroUsd"] == 0


def test_unknown_model_is_refused(account):
    response = _admit(account(), model="gpt-imaginary")
    assert response.status_code == 404


def test_settle_records_usage_and_is_idempotent_by_request_id(account):
    acc = account()
    request_id = uuid.uuid4().hex
    assert _admit(acc, request_id=request_id).status_code == 200
    settled = acc.post(
        "/v1/gateway/settle",
        {
            "workspaceId": acc.workspace_id,
            "model": "deepseek-flash",
            "requestId": request_id,
            "promptTokens": 1200,
            "completionTokens": 300,
        },
    )
    assert settled.status_code == 200, settled.text
    body = settled.json()
    assert body["promptTokens"] == 1200
    assert body["completionTokens"] == 300
    assert body["costKnown"] is False
    assert body["costMicroUsd"] is None

    duplicate = acc.post(
        "/v1/gateway/settle",
        {
            "workspaceId": acc.workspace_id,
            "model": "deepseek-flash",
            "requestId": request_id,
            "promptTokens": 1,
            "completionTokens": 1,
        },
    )
    assert duplicate.status_code == 409

    usage = acc.get("/v1/gateway/usage", params={"workspaceId": acc.workspace_id})
    assert usage.status_code == 200
    items = usage.json()["usage"]
    assert len(items) == 1
    assert items[0]["requestId"] == request_id


def test_budget_exhaustion_blocks_admission(account):
    acc = account()
    set_budget = acc.post(
        "/v1/gateway/budget",
        {"workspaceId": acc.workspace_id, "monthlyMicroUsd": 1000},
    )
    assert set_budget.status_code == 200, set_budget.text
    assert set_budget.json()["monthlyMicroUsd"] == 1000

    first = _admit(acc, estimate=600)
    assert first.status_code == 200
    assert first.json()["reservedMicroUsd"] == 600

    second = _admit(acc, estimate=600)
    assert second.status_code == 402
    assert second.json()["error"]["status"] == 402

    status = acc.get("/v1/gateway/usage", params={"workspaceId": acc.workspace_id}).json()["budget"]
    assert status["reservedMicroUsd"] == 600
    assert status["remainingMicroUsd"] == 400
    assert status["exhausted"] is False


def test_settlement_releases_the_reservation(account):
    acc = account()
    acc.post("/v1/gateway/budget", {"workspaceId": acc.workspace_id, "monthlyMicroUsd": 5000})
    request_id = uuid.uuid4().hex
    assert _admit(acc, estimate=1500, request_id=request_id).status_code == 200
    settled = acc.post(
        "/v1/gateway/settle",
        {
            "workspaceId": acc.workspace_id,
            "model": "deepseek-flash",
            "requestId": request_id,
            "promptTokens": 10,
            "completionTokens": 5,
            "costMicroUsd": 900,
            "releasedReservationMicroUsd": 1500,
        },
    )
    assert settled.status_code == 200, settled.text
    assert settled.json()["costKnown"] is True
    status = acc.get("/v1/gateway/usage", params={"workspaceId": acc.workspace_id}).json()["budget"]
    assert status["reservedMicroUsd"] == 0
    assert status["spentMicroUsd"] == 900
    assert status["remainingMicroUsd"] == 4100


def test_rate_limit_is_enforced_per_user(settings):
    """The shared fixture raises the limit; this app uses a real 5/minute bucket."""

    import dataclasses

    from fastapi.testclient import TestClient

    from runtime.cloud.app import create_app

    tight = dataclasses.replace(settings, rate_limit_per_minute=5)
    with TestClient(create_app(tight)) as client:
        address = f"rl-{uuid.uuid4().hex[:8]}@example.test"
        assert client.post(
            "/v1/auth/register", json={"email": address, "password": "correct horse battery"}
        ).status_code == 202
        login = client.post("/v1/auth/login", json={"email": address, "password": "correct horse battery"})
        assert login.status_code == 200, login.text
        body = login.json()
        csrf = {"x-rf-csrf": body["csrfToken"]}
        workspace_id = body["workspaces"][0]["workspaceId"]
        codes = []
        for _ in range(8):
            response = client.post(
                "/v1/gateway/admit",
                headers=csrf,
                json={
                    "workspaceId": workspace_id,
                    "model": "deepseek-flash",
                    "requestId": uuid.uuid4().hex,
                },
            )
            codes.append(response.status_code)
        assert codes[:5] == [200] * 5, codes
        assert codes[5:] == [429, 429, 429], codes
        limited = client.post(
            "/v1/gateway/admit",
            headers=csrf,
            json={"workspaceId": workspace_id, "model": "deepseek-flash", "requestId": uuid.uuid4().hex},
        )
        assert limited.status_code == 429
        assert limited.headers.get("retry-after")


def test_byok_key_is_sealed_at_rest(account, db):
    acc = account()
    stored = acc.post(
        "/v1/gateway/byok",
        {"provider": "deepseek", "apiKey": "sk-test-0123456789abcdef"},
    )
    assert stored.status_code == 200, stored.text
    assert stored.json()["length"] == len("sk-test-0123456789abcdef")

    with db.read() as conn:
        ciphertext = one(conn, "SELECT ciphertext FROM byok_key WHERE user_id = :u", u=acc.user_id)[0]
    assert "sk-test" not in ciphertext
    assert ciphertext.startswith("v1.")

    hint = acc.get("/v1/gateway/byok").json()
    assert hint["present"] is True
    assert hint["provider"] == "deepseek"
    assert hint["prefix"] == "sk-t…"
    assert "key" not in hint or "apiKey" not in hint


def test_short_byok_key_is_refused(account):
    response = account().post("/v1/gateway/byok", {"provider": "deepseek", "apiKey": "short"})
    assert response.status_code == 400


def test_non_member_cannot_admit_or_spend(account, other_client):
    acc = account()
    email = f"outsider-{uuid.uuid4().hex[:8]}@example.test"
    other_client.post("/v1/auth/register", json={"email": email, "password": "correct horse"})
    login = other_client.post("/v1/auth/login", json={"email": email, "password": "correct horse"})
    csrf = login.json()["csrfToken"]
    response = other_client.post(
        "/v1/gateway/admit",
        headers={"x-rf-csrf": csrf},
        json={"workspaceId": acc.workspace_id, "model": "deepseek-flash", "requestId": uuid.uuid4().hex},
    )
    assert response.status_code == 403
