"""Orders, the payment sandbox and webhook idempotency (P6-05..P6-08).

The payment path is exercised end to end at the HTTP layer: create an order, open a
sandbox checkout, deliver a signed webhook, and check that credits exist exactly once.
The concurrency test is the important one — it delivers the same event from two threads
and asserts a single grant, because that is the failure a retry actually causes.
"""

from __future__ import annotations

import concurrent.futures

import pytest

from runtime.billing import (
    LIVE_PROVIDERS,
    LivePaymentsRefused,
    OrderNotFound,
    PaymentError,
    WebhookSignatureError,
    resolve_provider,
)


@pytest.fixture()
def billing(app):
    return app.state.container.billing


def _order(account, billing, plan_id="pro", key="order-key-1"):
    acc = account()
    created = acc.post(
        "/v1/billing/orders",
        {"workspaceId": acc.workspace_id, "planId": plan_id, "idempotencyKey": key},
    )
    assert created.status_code == 200, created.text
    return acc, created.json()


def test_order_creation_is_idempotent_and_starts_as_a_draft(account, billing):
    acc, order = _order(account, billing)
    assert order["state"] == "draft"
    assert order["amountCents"] == 3_900
    assert order["currency"] == "USD"
    assert order["duplicate"] is False

    again = acc.post(
        "/v1/billing/orders",
        {"workspaceId": acc.workspace_id, "planId": "pro", "idempotencyKey": "order-key-1"},
    ).json()
    assert again["orderId"] == order["orderId"]
    assert again["duplicate"] is True


def test_checkout_is_a_sandbox_session_not_a_real_charge(account, billing):
    acc, order = _order(account, billing)
    opened = acc.post(
        f"/v1/billing/orders/{order['orderId']}/checkout", {"workspaceId": acc.workspace_id}
    )
    assert opened.status_code == 200, opened.text
    body = opened.json()
    assert body["order"]["state"] == "pending"
    assert body["checkout"]["sandbox"] is True
    assert body["checkout"]["url"].startswith("sandbox://")
    assert body["checkout"]["sessionId"].startswith("sbx_")
    assert body["order"]["providerRef"] == body["checkout"]["sessionId"]


def test_paid_webhook_grants_the_plan_and_credits_exactly_once(account, billing):
    acc, order = _order(account, billing)
    acc.post(f"/v1/billing/orders/{order['orderId']}/checkout", {"workspaceId": acc.workspace_id})

    body, headers = billing.payments.succeed(order_id=order["orderId"], event_id="evt-1")
    paid = acc.client.post("/v1/billing/webhook", content=body, headers=headers)
    assert paid.status_code == 200, paid.text
    applied = paid.json()
    assert applied["state"] == "paid"
    assert applied["applied"] is True
    assert applied["granted"]["credits"] == 60_000
    assert applied["granted"]["plan"]["planId"] == "pro"

    overview = acc.get("/v1/billing/overview", {"workspaceId": acc.workspace_id}).json()
    assert overview["credits"] == 60_000
    assert overview["subscription"]["plan"]["planId"] == "pro"
    assert overview["sandbox"] is True

    # The provider retries the same event (this is normal), and nothing doubles.
    replayed = acc.client.post("/v1/billing/webhook", content=body, headers=headers).json()
    assert replayed["duplicate"] is True
    assert replayed["applied"] is False
    assert replayed["granted"]["applied"] is False
    assert acc.get("/v1/billing/overview", {"workspaceId": acc.workspace_id}).json()["credits"] == 60_000


def test_failed_payment_leaves_the_workspace_unpaid(account, billing):
    acc, order = _order(account, billing)
    acc.post(f"/v1/billing/orders/{order['orderId']}/checkout", {"workspaceId": acc.workspace_id})
    body, headers = billing.payments.fail(order_id=order["orderId"], event_id="evt-fail")
    failed = acc.client.post("/v1/billing/webhook", content=body, headers=headers)
    assert failed.status_code == 200, failed.text
    assert failed.json()["state"] == "failed"
    overview = acc.get("/v1/billing/overview", {"workspaceId": acc.workspace_id}).json()
    assert overview["credits"] == 0
    assert overview["subscription"]["plan"]["planId"] == "free"


def test_refund_revokes_the_granted_credits(account, billing):
    acc, order = _order(account, billing)
    acc.post(f"/v1/billing/orders/{order['orderId']}/checkout", {"workspaceId": acc.workspace_id})
    body, headers = billing.payments.succeed(order_id=order["orderId"], event_id="evt-2")
    acc.client.post("/v1/billing/webhook", content=body, headers=headers)

    refund_body = billing.payments.event_body(
        order_id=order["orderId"], kind="payment.refunded", event_id="evt-3"
    )
    refunded = acc.client.post(
        "/v1/billing/webhook", content=refund_body, headers=billing.payments.sign(refund_body)
    )
    assert refunded.status_code == 200, refunded.text
    assert refunded.json()["state"] == "refunded"
    assert refunded.json()["revoked"]["credits"] == -60_000
    assert acc.get("/v1/billing/overview", {"workspaceId": acc.workspace_id}).json()["credits"] == 0

    entries = acc.get("/v1/billing/credits", {"workspaceId": acc.workspace_id}).json()
    assert [entry["delta"] for entry in entries["entries"]] == [-60_000, 60_000]


def test_webhook_rejects_bad_signatures_stale_timestamps_and_unknown_kinds(account, billing):
    acc, order = _order(account, billing)
    body, headers = billing.payments.succeed(order_id=order["orderId"], event_id="evt-4")

    tampered = acc.client.post(
        "/v1/billing/webhook", content=body.replace(b"payment.succeeded", b"payment.succeeded "), headers=headers
    )
    assert tampered.status_code == 401
    assert "signature" in tampered.json()["error"]["message"]

    missing = acc.client.post("/v1/billing/webhook", content=body)
    assert missing.status_code == 401

    stale = billing.payments.sign(body, timestamp=1_000_000_000)
    expired = acc.client.post("/v1/billing/webhook", content=body, headers=stale)
    assert expired.status_code == 401
    assert "window" in expired.json()["error"]["message"]

    unknown_body = billing.payments.event_body(
        order_id=order["orderId"], kind="payment.teleported", event_id="evt-5"
    )
    unknown = acc.client.post(
        "/v1/billing/webhook", content=unknown_body, headers=billing.payments.sign(unknown_body)
    )
    assert unknown.status_code == 400
    assert "unsupported webhook kind" in unknown.json()["error"]["message"]


def test_order_visibility_is_tenant_scoped(account, billing, other_client):
    acc, order = _order(account, billing)
    other_client.post(
        "/v1/auth/register", json={"email": "stranger@example.test", "password": "correct horse battery"}
    )
    stranger = other_client.post(
        "/v1/auth/login", json={"email": "stranger@example.test", "password": "correct horse battery"}
    ).json()
    stranger_workspace = stranger["workspaces"][0]["workspaceId"]

    # Inside their own workspace the stranger's answer is "no such order": the order id
    # belongs to somebody else, and confirming that would leak its existence.
    leaked = other_client.get(
        f"/v1/billing/orders/{order['orderId']}", params={"workspaceId": stranger_workspace}
    )
    assert leaked.status_code == 404
    # Reaching into the owner's workspace is refused by the tenant check before the
    # order is even looked up.
    probed = other_client.get(
        f"/v1/billing/orders/{order['orderId']}", params={"workspaceId": acc.workspace_id}
    )
    assert probed.status_code == 403
    assert "not a member" in probed.json()["error"]["message"]


def test_members_cannot_buy_a_plan(account, billing, other_client):
    acc = account()
    other_client.post(
        "/v1/auth/register", json={"email": "buyer@example.test", "password": "correct horse battery"}
    )
    member = other_client.post(
        "/v1/auth/login", json={"email": "buyer@example.test", "password": "correct horse battery"}
    ).json()
    added = acc.post(
        f"/v1/workspaces/{acc.workspace_id}/members",
        {"userId": member["userId"], "role": "member"},
    )
    assert added.status_code == 200, added.text

    attempt = other_client.post(
        "/v1/billing/orders",
        json={"workspaceId": acc.workspace_id, "planId": "pro", "idempotencyKey": "member-buy"},
        headers={"x-rf-csrf": member["csrfToken"]},
    )
    assert attempt.status_code == 403
    assert "role" in attempt.json()["error"]["message"]


def test_concurrent_duplicate_webhooks_grant_once(account, billing):
    acc, order = _order(account, billing)
    acc.post(f"/v1/billing/orders/{order['orderId']}/checkout", {"workspaceId": acc.workspace_id})
    body, headers = billing.payments.succeed(order_id=order["orderId"], event_id="evt-race")

    def deliver():
        return billing.webhook(body=body, headers=headers)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: deliver(), range(2)))

    applied = [item for item in results if item["applied"]]
    duplicates = [item for item in results if item["duplicate"]]
    assert len(applied) == 1, results
    assert len(duplicates) == 1, results
    assert acc.get("/v1/billing/overview", {"workspaceId": acc.workspace_id}).json()["credits"] == 60_000
    entries = acc.get("/v1/billing/credits", {"workspaceId": acc.workspace_id}).json()["entries"]
    assert len(entries) == 1


def test_live_payment_providers_are_refused_at_startup(billing):
    assert "stripe" in LIVE_PROVIDERS
    for provider in LIVE_PROVIDERS:
        with pytest.raises(LivePaymentsRefused) as raised:
            resolve_provider(provider, secret=b"x" * 32)
        assert raised.value.status == 500
    with pytest.raises(PaymentError):
        resolve_provider("santander", secret=b"x" * 32)
    assert resolve_provider("sandbox", secret=b"x" * 32).sandbox_only is True


def test_webhook_for_an_unknown_order_is_a_404(billing):
    body = billing.payments.event_body(
        order_id="3f1f0d3c-0000-4000-8000-000000000000", kind="payment.succeeded", event_id="evt-x"
    )
    with pytest.raises(OrderNotFound):
        billing.webhook(body=body, headers=billing.payments.sign(body))
    with pytest.raises(WebhookSignatureError):
        billing.webhook(body=body, headers={"x-rf-signature": "v1=deadbeef", "x-rf-timestamp": "1"})
