"""Commercial surface: UI numbers, rollback, operator console, abuse, privacy, drill.

The point of these tests is that the numbers a person sees are the numbers the ledger
holds. Nothing here recomputes a total on the client or in the report; every assertion
compares an HTTP payload against a row in PostgreSQL.
"""

from __future__ import annotations

import dataclasses
import hashlib
import pathlib
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from runtime.cloud.app import create_app
from runtime.market.abuse import AbuseError, AbuseGuard

from tests.cloud.support import login, new_public_key

WEB_DIST = pathlib.Path(__file__).resolve().parents[2] / "apps" / "web" / "dist"
MANIFEST = {
    "schema": "rf.extension.v1",
    "entry": "skill.md",
    "files": ["skill.md"],
    "permissions": ["files.read"],
}


def _field_names(node) -> set[str]:
    """Every mapping key in the payload, at any depth."""

    if isinstance(node, dict):
        names = {str(key) for key in node}
        for value in node.values():
            names |= _field_names(value)
        return names
    if isinstance(node, list):
        names: set[str] = set()
        for item in node:
            names |= _field_names(item)
        return names
    return set()


def _field_values(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from _field_values(value)
    elif isinstance(node, list):
        for item in node:
            yield from _field_values(item)
    else:
        yield node


def new_account(client, email: str | None = None):
    """A second account on its own client: two clients must not share session cookies."""

    address = email or f"user-{uuid.uuid4().hex[:8]}@example.test"
    created = client.post(
        "/v1/auth/register", json={"email": address, "password": "correct horse battery"}
    )
    assert created.status_code in (200, 201, 202), created.text
    return login(client, address)


def _digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _operator_client(settings, db, email: str) -> TestClient:
    """An app whose operator email allowlist seeds `is_operator` at registration.

    Since S-02 the runtime check is the database role (`app_user.is_operator`),
    not the allowlist. If the account already exists (registered on a different
    client), grant the role directly — that is what an operator-grant does.
    """
    from sqlalchemy import text as _text

    operator_settings = dataclasses.replace(settings, operator_emails=(email.lower(),))
    with db.begin() as conn:
        conn.execute(
            _text("UPDATE app_user SET is_operator = true WHERE email_key = :k"),
            {"k": email.strip().lower()},
        )
    return TestClient(create_app(operator_settings, db=db))


def _login_operator(operator: TestClient, account) -> dict:
    logged = operator.post("/v1/auth/login", json={"email": account.email, "password": account.password})
    assert logged.status_code == 200, logged.text
    return {"x-rf-csrf": logged.json()["csrfToken"]}


def _publisher_id(db, slug: str) -> str:
    with db.begin() as conn:
        return str(conn.execute(text("SELECT id FROM publisher WHERE slug = :s"), {"s": slug}).scalar_one())


def _subscribe(account, billing, *, plan_id="pro", key="drill-1"):
    created = account.post(
        "/v1/billing/orders",
        {"workspaceId": account.workspace_id, "planId": plan_id, "idempotencyKey": key},
    )
    assert created.status_code == 200, created.text
    order = created.json()
    opened = account.post(
        f"/v1/billing/orders/{order['orderId']}/checkout", {"workspaceId": account.workspace_id}
    )
    assert opened.status_code == 200, opened.text
    body, headers = billing.payments.succeed(order_id=order["orderId"], event_id=f"evt-{key}")
    paid = account.client.post("/v1/billing/webhook", content=body, headers=headers)
    assert paid.status_code == 200, paid.text
    return order


# -- P6-09: the UI numbers are the ledger numbers -------------------------------


def test_overview_numbers_are_read_from_the_ledger(account, app):
    acc = account()
    billing = app.state.container.billing
    _subscribe(acc, billing)

    overview = acc.get("/v1/billing/overview", {"workspaceId": acc.workspace_id}).json()
    entries = acc.get("/v1/billing/credits", {"workspaceId": acc.workspace_id}).json()

    ledger_balance = billing.ledger.balance(workspace_id=acc.workspace_id)
    assert overview["credits"] == ledger_balance == 60_000
    assert sum(entry["delta"] for entry in entries["entries"]) == overview["credits"]
    assert entries["balance"] == overview["credits"]
    assert overview["subscription"]["plan"]["planId"] == "pro"
    # The UI shows a sandbox badge; this flag is what makes it honest.
    assert overview["sandbox"] is True
    assert overview["provider"] == "sandbox"


def test_the_built_bundle_calls_the_billing_endpoints():
    bundle = WEB_DIST / "app.js"
    if not bundle.is_file():
        pytest.skip("apps/web/dist is not built; run node apps/web/scripts/build.mjs")
    script = bundle.read_text(encoding="utf-8", errors="replace")
    for endpoint in ("/v1/billing/plans", "/v1/billing/overview", "/v1/billing/orders"):
        assert endpoint in script, f"{endpoint} is missing from the built console"


# -- P6-13: rollback to the previous approved version --------------------------


def test_update_offer_carries_a_rollback_target(account, settings, db):
    acc = account()
    _, public_key = new_public_key()
    registered = acc.post(
        "/v1/market/publishers",
        {"slug": "rollback-labs", "name": "Rollback", "contact": acc.email, "publicKey": public_key},
    )
    assert registered.status_code == 200, registered.text

    with _operator_client(settings, db, acc.email) as operator:
        headers = _login_operator(operator, acc)
        verified = operator.post(
            f"/v1/admin/publishers/{_publisher_id(db, 'rollback-labs')}/state",
            json={"state": "verified"},
            headers=headers,
        )
        assert verified.status_code == 200, verified.text

        for version, artifact in (("1.0.0", b"artifact-v1"), ("2.0.0", b"artifact-v2")):
            submitted = acc.post(
                "/v1/market/submissions",
                {
                    "publisher": "rollback-labs",
                    "extensionId": "skill.rollback",
                    "kind": "skill",
                    "name": "Rollback skill",
                    "version": version,
                    "digestSha256": _digest(artifact),
                    "sizeBytes": 1024,
                    "manifest": MANIFEST,
                    "permissions": ["files.read"],
                    "licence": "MIT",
                    "summary": "rollback test skill",
                },
            )
            assert submitted.status_code == 200, submitted.text
            version_id = submitted.json()["versionId"]
            decided = operator.post(
                f"/v1/admin/reviews/{version_id}/decision", json={"approve": True}, headers=headers
            )
            assert decided.status_code == 200, decided.text

        forward = acc.post(
            "/v1/market/updates", {"installed": [{"extensionId": "skill.rollback", "version": "1.0.0"}]}
        ).json()

    offer = forward["updates"][0]
    assert offer["installedVersion"] == "1.0.0"
    assert offer["availableVersion"] == "2.0.0"
    assert offer["requiresConfirmation"] is True  # a major bump needs a human on the device
    assert "rollbackTo" not in offer  # nothing older than 1.0.0 is published
    assert forward["rollback"] == []

    back = acc.post(
        "/v1/market/updates", {"installed": [{"extensionId": "skill.rollback", "version": "2.0.0"}]}
    ).json()
    assert back["updates"] == []
    rollback = back["rollback"][0]
    assert rollback["rollbackTo"] == "1.0.0"
    assert rollback["rollbackDigestSha256"] == _digest(b"artifact-v1")


# -- P6-14: the operator console never reads private research ------------------


def test_admin_overview_reports_aggregate_counts_only(account, settings, db):
    acc = account()
    with _operator_client(settings, db, acc.email) as operator:
        headers = _login_operator(operator, acc)
        overview = operator.get("/v1/admin/overview", headers=headers)
        assert overview.status_code == 200, overview.text
        body = overview.json()

    assert set(body) == {"accounts", "market", "billing", "redaction"}
    assert "aggregate counts only" in body["redaction"]
    assert body["billing"]["provider"] == "sandbox"
    assert "not revenue" in body["billing"]["note"]
    # No field name may advertise personal or research content, and no value may carry
    # an address. The sentence in `redaction` names the things it excludes on purpose.
    names = _field_names(body)
    leaked = names & {
        "email",
        "emails",
        "email_key",
        "fingerprint",
        "payload",
        "payloads",
        "token",
        "thesis",
        "chapter",
        "manuscript",
    }
    assert not leaked, f"operator overview exposes fields: {sorted(leaked)}"
    values = [value for value in _field_values(body) if isinstance(value, str)]
    assert not any("@" in value for value in values), "operator overview carries an address"
    # Any account created by this test counts as exactly one row, never as a listing.
    assert isinstance(body["accounts"]["users"], int)


def test_a_non_operator_cannot_read_the_console(account):
    acc = account()
    assert acc.get("/v1/admin/overview").status_code == 403
    assert acc.get("/v1/admin/abuse-signals").status_code == 403


# -- P6-15: rate limits that leave an audit trail ------------------------------


def test_the_guard_blocks_above_the_window_and_records_every_call(db):
    guard = AbuseGuard(db)
    for _ in range(30):
        guard.guard(action="report", subject="ws-audit")
    with pytest.raises(AbuseError) as refused:
        guard.guard(action="report", subject="ws-audit")
    assert refused.value.status == 429
    assert "60 minutes" in str(refused.value)

    signals = guard.signals(action="report", limit=200)
    assert len(signals) == 31
    assert signals[0]["outcome"] == "blocked"
    assert sum(1 for signal in signals if signal["outcome"] == "counted") == 30
    assert all(signal["subject"] == "ws-audit" for signal in signals)


def test_a_guarded_action_leaves_a_row_an_operator_can_read(account, settings, db):
    acc = account()
    reported = acc.post(
        "/v1/market/reports",
        {"workspaceId": acc.workspace_id, "extensionId": "skill.none", "reason": "spam", "detail": "noise"},
    )
    assert reported.status_code == 200, reported.text

    with _operator_client(settings, db, acc.email) as operator:
        headers = _login_operator(operator, acc)
        response = operator.get("/v1/admin/abuse-signals", params={"action": "report"}, headers=headers)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["signals"], "the guarded call left no audit row"
    assert payload["signals"][0]["action"] == "report"
    assert payload["signals"][0]["outcome"] == "counted"


# -- P6-16: retention and the subscription policy ------------------------------


def test_deletion_removes_a_solo_workspace_and_its_subscription(account, app, db):
    """Nobody else can see a solo workspace, so erasure takes it away with the account."""

    acc = account()
    _subscribe(acc, app.state.container.billing)
    before = acc.get("/v1/billing/overview", {"workspaceId": acc.workspace_id}).json()
    assert before["subscription"]["state"] == "active"

    deleted = acc.post("/v1/privacy/delete", {"confirm": True})
    assert deleted.status_code == 200, deleted.text
    body = deleted.json()
    assert str(acc.workspace_id) in body["ownedWorkspacesDeleted"]
    assert body["ownedWorkspacesTransferred"] == []

    with db.read() as conn:
        workspace = conn.execute(
            text("SELECT count(*) FROM workspace WHERE id = :w"), {"w": acc.workspace_id}
        ).scalar_one()
        subscription = conn.execute(
            text("SELECT count(*) FROM subscription WHERE workspace_id = :w"), {"w": acc.workspace_id}
        ).scalar_one()
    assert workspace == 0
    assert subscription == 0, "the subscription row belongs to the workspace that went away"


def test_deletion_transfers_a_shared_workspace_to_its_other_member(account, app, db, other_client):
    acc = account()
    _subscribe(acc, app.state.container.billing)
    mate = new_account(other_client)
    invited = acc.post(
        f"/v1/workspaces/{acc.workspace_id}/members", {"userId": mate.user_id, "role": "member"}
    )
    assert invited.status_code == 200, invited.text

    deleted = acc.post("/v1/privacy/delete", {"confirm": True})
    assert deleted.status_code == 200, deleted.text
    body = deleted.json()
    assert body["ownedWorkspacesDeleted"] == []
    assert [item["workspaceId"] for item in body["ownedWorkspacesTransferred"]] == [str(acc.workspace_id)]
    assert body["ownedWorkspacesTransferred"][0]["newOwner"] == str(mate.user_id)
    assert str(acc.workspace_id) in body["cancelledSubscriptions"]

    with db.read() as conn:
        owner = conn.execute(
            text("SELECT owner_id FROM workspace WHERE id = :w"), {"w": acc.workspace_id}
        ).scalar_one()
        state = conn.execute(
            text("SELECT state FROM subscription WHERE workspace_id = :w"), {"w": acc.workspace_id}
        ).scalar_one()
        role = conn.execute(
            text("SELECT role FROM membership WHERE workspace_id = :w AND user_id = :u"),
            {"w": acc.workspace_id, "u": mate.user_id},
        ).scalar_one()
        gone = conn.execute(
            text("SELECT count(*) FROM membership WHERE workspace_id = :w AND user_id = :u"),
            {"w": acc.workspace_id, "u": acc.user_id},
        ).scalar_one()
    assert str(owner) == str(mate.user_id), "the workspace survives with a new owner"
    assert state == "cancelled"
    assert role == "owner"
    assert gone == 0


def test_the_retention_policy_is_published(account):
    acc = account()
    policy = acc.get("/v1/privacy/retention").json()
    assert set(policy) == {"sessions", "loginAttempts", "usageHolds", "deletion", "note"}
    assert "30 days" in policy["loginAttempts"]
    assert "no automated purge job" in policy["note"]

    export = acc.post("/v1/privacy/export", {})
    assert export.status_code == 200, export.text
    body = export.json()
    assert body["artifact"] and body["bytes"] > 0
    assert any("password hash" in item.lower() for item in body["excludes"])


# -- P6-17: the full commercial drill, reproducible and sandbox-only -----------


def test_full_commercial_drill_is_reproducible_without_real_money(account, app, db):
    acc = account()
    billing = app.state.container.billing

    plans = acc.get("/v1/billing/plans").json()["plans"]
    assert [plan["planId"] for plan in plans] == ["free", "pro", "team"]

    preview = acc.post(
        "/v1/billing/subscription/preview", {"workspaceId": acc.workspace_id, "planId": "pro"}
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["direction"] == "upgrade"

    order = _subscribe(acc, billing, key="drill-pay")
    overview = acc.get("/v1/billing/overview", {"workspaceId": acc.workspace_id}).json()
    assert overview["credits"] == 60_000
    assert overview["subscription"]["plan"]["planId"] == "pro"

    billing.pricing.register(
        price_id="price-deepseek-flash",
        model="deepseek-flash",
        prompt_micro_usd_per_mtok=140_000,
        completion_micro_usd_per_mtok=280_000,
        source="test-fixture",
    )
    hold = billing.usage.reserve(
        workspace_id=acc.workspace_id,
        request_id="req-drill-1",
        model="deepseek-flash",
        max_prompt_tokens=2_000_000,
        max_completion_tokens=1_000_000,
    )
    assert hold["heldMicroUsd"] > 0
    settled = billing.usage.settle(
        request_id="req-drill-1", prompt_tokens=2_000_000, completion_tokens=1_000_000
    )
    assert settled["creditsCharged"] == -560  # ledger rows are signed: 560 credits spent
    after_use = acc.get("/v1/billing/overview", {"workspaceId": acc.workspace_id}).json()
    assert after_use["credits"] == 60_000 - 560

    refund_body = billing.payments.event_body(
        order_id=order["orderId"], kind="payment.refunded", event_id="evt-drill-refund"
    )
    refunded = acc.client.post(
        "/v1/billing/webhook", content=refund_body, headers=billing.payments.sign(refund_body)
    )
    assert refunded.status_code == 200, refunded.text
    assert refunded.json()["state"] == "refunded"
    final = acc.get("/v1/billing/overview", {"workspaceId": acc.workspace_id}).json()
    assert final["credits"] == -560  # the usage was spent before the refund arrived
    assert final["subscription"]["plan"]["planId"] == "free"

    # The expiry leg needs a subscription that is still paid for: the refund above
    # already returned this workspace to the free plan on purpose.
    _subscribe(acc, billing, plan_id="team", key="drill-pay-2")
    with db.begin() as conn:
        conn.execute(
            text(
                "UPDATE subscription SET state = 'active', period_end = now() - interval '1 hour' "
                "WHERE workspace_id = :w"
            ),
            {"w": acc.workspace_id},
        )
    expired = acc.get("/v1/billing/overview", {"workspaceId": acc.workspace_id}).json()
    assert expired["subscription"]["state"] == "past_due"
    assert expired["subscription"]["plan"]["planId"] == "free"
    assert expired["subscription"]["previousPlan"] == "team"
