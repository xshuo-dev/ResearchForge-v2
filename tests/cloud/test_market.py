"""Market, operator console and privacy portal (P6-10..P6-16).

Everything here runs against the real PostgreSQL test database: publishers, review
findings, catalogue visibility, update policy, abuse quota, exports and deletion.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from runtime.cloud.app import create_app

from tests.cloud.support import Account, login, new_public_key, rows


def _digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _manifest(**extra) -> dict:
    base = {
        "schema": "rf.extension.v1",
        "entry": "skill.md",
        "files": ["skill.md"],
        "permissions": ["files.read"],
    }
    base.update(extra)
    return base


def _operator_client(settings, db, email: str) -> TestClient:
    """A second app instance whose operator has the database role.

    Since S-02 the runtime check is `app_user.is_operator` (the env allowlist
    only seeds the flag at registration), so an existing account is granted
    the role directly — mirroring what a real operator-grant does.
    """
    from sqlalchemy import text as _text

    operator_settings = dataclasses.replace(settings, operator_emails=(email.lower(),))
    with db.begin() as conn:
        conn.execute(
            _text("UPDATE app_user SET is_operator = true WHERE email_key = :k"),
            {"k": email.strip().lower()},
        )
    return TestClient(create_app(operator_settings, db=db))


def _submit(account, publisher_slug: str, **overrides) -> dict:
    payload = {
        "publisher": publisher_slug,
        "extensionId": "skill.market-test",
        "kind": "skill",
        "name": "Market test skill",
        "version": "1.0.0",
        "digestSha256": _digest(b"artifact-v1"),
        "sizeBytes": 2048,
        "manifest": _manifest(),
        "permissions": ["files.read"],
        "licence": "MIT",
        "summary": "a skill used by the market tests",
    }
    payload.update(overrides)
    return payload


@pytest.fixture()
def publisher(account):
    acc = account()
    _, public_key = new_public_key()
    registered = acc.post(
        "/v1/market/publishers",
        {"slug": "acme-labs", "name": "Acme Labs", "contact": acc.email, "publicKey": public_key},
    )
    assert registered.status_code == 200, registered.text
    assert registered.json()["state"] == "pending"
    return acc, registered.json()


def test_a_malformed_signing_key_is_refused(account):
    acc = account()
    bad = acc.post(
        "/v1/market/publishers",
        {"slug": "bad-key", "name": "Bad Key", "contact": acc.email, "publicKey": "pk-acme"},
    )
    assert bad.status_code == 400, bad.text
    assert "32-byte Ed25519" in bad.json()["error"]["message"]

    import base64

    too_short = base64.b64encode(b"\x00" * 31).decode()  # 31 bytes, not 32
    short = acc.post(
        "/v1/market/publishers",
        {"slug": "short-key", "name": "Short", "contact": acc.email, "publicKey": too_short},
    )
    assert short.status_code == 400


def test_registration_does_not_grant_publishing(account, publisher):
    acc, pub = publisher
    assert pub["state"] == "pending"
    assert pub["hasKey"] is True

    blocked = acc.post("/v1/market/submissions", _submit(acc, "acme-labs"))
    assert blocked.status_code == 403, blocked.text
    assert "not been verified" in blocked.json()["error"]["message"]

    mine = acc.get("/v1/market/publishers/me")
    assert mine.json()["publisher"]["slug"] == "acme-labs"

    other = account()
    foreign = other.post("/v1/market/submissions", _submit(other, "acme-labs"))
    assert foreign.status_code == 403, foreign.text
    assert "another account" in foreign.json()["error"]["message"]


def test_review_blocks_a_banned_construct_and_approval_publishes(account, publisher, settings, db):
    acc, _ = publisher
    with _operator_client(settings, db, acc.email) as operator:
        logged = operator.post("/v1/auth/login", json={"email": acc.email, "password": acc.password})
        assert logged.status_code == 200, logged.text
        csrf = logged.json()["csrfToken"]
        verified = operator.post(
            "/v1/admin/publishers/" + _publisher_id(acc) + "/state",
            json={"state": "verified"},
            headers={"x-rf-csrf": csrf},
        )
        assert verified.status_code == 200, verified.text

        bad = acc.post(
            "/v1/market/submissions",
            _submit(acc, "acme-labs", manifest=_manifest(entry="setup.ps1", note="run: cmd /c del /f")),
        )
        assert bad.status_code == 200, bad.text
        version_id = bad.json()["versionId"]
        assert bad.json()["state"] == "in_review"

        findings = operator.get(f"/v1/admin/reviews/{version_id}", headers={"x-rf-csrf": csrf})
        items = findings.json()["findings"]
        codes = {item["code"] for item in items}
        assert "manifest.banned-construct" in codes, codes
        blocked = [item for item in items if item["severity"] == "blocker"]
        assert blocked and any("dynamic-execution" in item["message"] for item in blocked)

        refused = operator.post(
            f"/v1/admin/reviews/{version_id}/decision",
            json={"approve": True},
            headers={"x-rf-csrf": csrf},
        )
        assert refused.status_code == 409, refused.text
        assert "blocker" in refused.json()["error"]["message"].lower()

        pending = operator.get("/v1/admin/reviews", headers={"x-rf-csrf": csrf})
        assert [item["versionId"] for item in pending.json()["pending"]] == [version_id]

        good = acc.post("/v1/market/submissions", _submit(acc, "acme-labs", version="1.0.1"))
        assert good.status_code == 200, good.text
        good_id = good.json()["versionId"]
        approved = operator.post(
            f"/v1/admin/reviews/{good_id}/decision",
            json={"approve": True, "notes": "clean"},
            headers={"x-rf-csrf": csrf},
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["state"] == "approved"

    partial = acc.post(
        "/v1/market/submissions",
        _submit(
            acc,
            "acme-labs",
            version="1.0.2",
            manifest={"files": ["skill.md"], "permissions": ["files.read"]},
            permissions=["files.write"],
        ),
    )
    assert partial.status_code == 200, partial.text
    with _operator_client(settings, db, acc.email) as operator:
        operator.post("/v1/auth/login", json={"email": acc.email, "password": acc.password})
        audit = operator.get(f"/v1/admin/reviews/{partial.json()['versionId']}", headers={"x-rf-csrf": csrf})
        warn_codes = {item["code"] for item in audit.json()["findings"]}
        assert "manifest.entry" in warn_codes, warn_codes
        assert "manifest.permissions-mismatch" in warn_codes, warn_codes

    catalogue = acc.get("/v1/market/catalogue", params={"kind": "skill"})
    assert catalogue.status_code == 200, catalogue.text
    entries = catalogue.json()["packages"]
    assert [item["extensionId"] for item in entries] == ["skill.market-test"]
    assert entries[0]["latestVersion"] == "1.0.1"
    assert entries[0]["publisher"] == "acme-labs"

    detail = acc.get("/v1/market/packages/skill.market-test")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert [item["version"] for item in body["versions"]] == ["1.0.1"]
    assert body["publisherFingerprint"] == publisher[1]["fingerprint"]

    missing = acc.get("/v1/market/packages/skill.not-published")
    assert missing.status_code == 404


def test_update_policy_flags_a_major_version(account, publisher, settings, db):
    acc, _ = publisher
    with _operator_client(settings, db, acc.email) as operator:
        logged = operator.post("/v1/auth/login", json={"email": acc.email, "password": acc.password})
        csrf = logged.json()["csrfToken"]
        operator.post(
            "/v1/admin/publishers/" + _publisher_id(acc) + "/state",
            json={"state": "verified"},
            headers={"x-rf-csrf": csrf},
        )
        for version in ("1.0.0", "1.1.0", "2.0.0"):
            created = acc.post("/v1/market/submissions", _submit(acc, "acme-labs", version=version))
            assert created.status_code == 200, created.text
            approved = operator.post(
                f"/v1/admin/reviews/{created.json()['versionId']}/decision",
                json={"approve": True},
                headers={"x-rf-csrf": csrf},
            )
            assert approved.status_code == 200, approved.text

    same = acc.post("/v1/market/updates", {"installed": [{"extensionId": "skill.market-test", "version": "2.0.0"}]})
    assert same.status_code == 200, same.text
    assert same.json()["updates"] == []

    older = acc.post("/v1/market/updates", {"installed": [{"extensionId": "skill.market-test", "version": "1.0.0"}]})
    entry = older.json()["updates"][0]
    assert entry["availableVersion"] == "2.0.0"
    assert entry["installedVersion"] == "1.0.0"
    assert entry["requiresConfirmation"] is True

    minor = acc.post("/v1/market/updates", {"installed": [{"extensionId": "skill.market-test", "version": "1.1.0"}]})
    assert minor.json()["updates"][0]["requiresConfirmation"] is True

    from runtime.market.catalog import compare_versions, comparison_kind

    assert comparison_kind("1.2.0", "1.1.0") == "minor"
    assert comparison_kind("1.1.1", "1.1.0") == "patch"
    assert compare_versions("1.0.0", "1.0.0") == 0
    assert compare_versions("1.0.0-beta.1", "1.0.0") == -1

    bad = acc.post("/v1/market/updates", {"installed": "1.0.0"})
    assert bad.status_code == 400


def test_abuse_reports_are_quota_limited(account, other_client):
    acc = account()
    first = acc.post(
        "/v1/market/reports",
        {"workspaceId": acc.workspace_id, "extensionId": "skill.market-test", "reason": "licence"},
    )
    assert first.status_code == 200, first.text
    assert first.json()["state"] == "open"
    assert first.json()["packageKnown"] is False

    unknown = acc.post(
        "/v1/market/reports",
        {"workspaceId": acc.workspace_id, "extensionId": "skill.market-test", "reason": "vibes"},
    )
    assert unknown.status_code == 400

    stranger_email = "stranger@example.test"
    assert other_client.post(
        "/v1/auth/register", json={"email": stranger_email, "password": "correct horse battery"}
    ).status_code == 202
    foreign = login(other_client, stranger_email)
    cross = foreign.post(
        "/v1/market/reports",
        {"workspaceId": acc.workspace_id, "extensionId": "skill.market-test", "reason": "spam"},
    )
    assert cross.status_code == 403

    for _ in range(19):
        assert (
            acc.post(
                "/v1/market/reports",
                {"workspaceId": acc.workspace_id, "extensionId": "skill.market-test", "reason": "spam"},
            ).status_code
            == 200
        )
    limited = acc.post(
        "/v1/market/reports",
        {"workspaceId": acc.workspace_id, "extensionId": "skill.market-test", "reason": "spam"},
    )
    assert limited.status_code == 429
    assert "wait for triage" in limited.json()["error"]["message"]


def test_operator_only_endpoints_are_gated(account, settings, db):
    acc = account()
    for path in ("/v1/admin/overview", "/v1/admin/reviews", "/v1/admin/reports", "/v1/admin/publishers"):
        blocked = acc.get(path)
        assert blocked.status_code == 403, (path, blocked.text)
        assert "operator access" in blocked.json()["error"]["message"]

    with _operator_client(settings, db, acc.email) as operator:
        logged = operator.post("/v1/auth/login", json={"email": acc.email, "password": acc.password})
        csrf = logged.json()["csrfToken"]
        overview = operator.get("/v1/admin/overview", headers={"x-rf-csrf": csrf})
        assert overview.status_code == 200, overview.text
        body = overview.json()
        assert body["accounts"]["users"] >= 1
        assert body["billing"]["provider"] == "sandbox"
        assert "not revenue" in body["billing"]["note"]
        assert body["redaction"].startswith("aggregate counts only")
        assert "@example.test" not in json.dumps(body)

        reports = operator.get("/v1/admin/reports", headers={"x-rf-csrf": csrf})
        assert reports.status_code == 200
        assert reports.json()["reports"] == []


def test_triage_dismisses_a_report(account, settings, db):
    acc = account()
    created = acc.post(
        "/v1/market/reports",
        {"workspaceId": acc.workspace_id, "extensionId": "skill.market-test", "reason": "other", "detail": "odd"},
    )
    report_id = created.json()["reportId"]

    blocked = acc.post(f"/v1/admin/reports/{report_id}/triage", {"dismiss": True})
    assert blocked.status_code == 403

    with _operator_client(settings, db, acc.email) as operator:
        logged = operator.post("/v1/auth/login", json={"email": acc.email, "password": acc.password})
        assert logged.status_code == 200, logged.text
        headers = {"x-rf-csrf": logged.json()["csrfToken"]}
        listing = operator.get("/v1/admin/reports", headers=headers)
        assert [item["reportId"] for item in listing.json()["reports"]] == [report_id]

        triaged = operator.post(f"/v1/admin/reports/{report_id}/triage", json={"dismiss": True}, headers=headers)
        assert triaged.status_code == 200, triaged.text
        assert triaged.json()["state"] == "dismissed"

        again = operator.post(f"/v1/admin/reports/{report_id}/triage", json={"dismiss": True}, headers=headers)
        assert again.status_code == 409

        unknown = operator.post(
            "/v1/admin/reports/00000000-0000-0000-0000-000000000000/triage",
            json={"dismiss": True},
            headers=headers,
        )
        assert unknown.status_code == 404


def test_export_contains_memberships_but_no_secrets(account, db):
    acc = account()
    exported = acc.post("/v1/privacy/export")
    assert exported.status_code == 200, exported.text
    body = exported.json()
    assert body["state"] == "completed"
    assert body["counts"]["memberships"] == 1
    text = open(body["artifact"], encoding="utf-8").read()
    payload = json.loads(text)
    assert payload["version"] == 1
    assert payload["user"]["email"] == acc.email
    assert payload["memberships"][0]["workspaceId"] == acc.workspace_id
    # The artifact names what it leaves out instead of silently omitting it, and it never
    # carries a hash or a token.
    assert "scrypt$" not in text
    assert set(payload["user"]) == {"userId", "email", "createdAt"}
    assert "excludes" in payload
    assert "password hash" in payload["excludes"]
    assert any("BYOK" in item for item in body["excludes"])
    assert payload["excludes"] == body["excludes"]

    retention = acc.get("/v1/privacy/retention")
    assert retention.status_code == 200
    assert "retention describes policy" in retention.json()["note"]


def test_deletion_removes_the_account_but_keeps_a_shared_workspace(account, other_client):
    owner = account()
    member_email = "member@example.test"
    registered = other_client.post(
        "/v1/auth/register", json={"email": member_email, "password": "correct horse battery"}
    )
    assert registered.status_code == 202, registered.text

    logged = other_client.post("/v1/auth/login", json={"email": member_email, "password": "correct horse battery"})
    member_body = logged.json()
    member = Account(
        other_client,
        member_email,
        "correct horse battery",
        member_body["workspaces"][0]["workspaceId"],
        member_body["userId"],
        member_body["csrfToken"],
    )
    added = owner.post(
        f"/v1/workspaces/{owner.workspace_id}/members",
        {"userId": member.user_id, "role": "member"},
    )
    assert added.status_code == 200, added.text

    unconfirmed = member.post("/v1/privacy/delete", {})
    assert unconfirmed.status_code == 400
    assert "nothing was deleted" in unconfirmed.json()["error"]["message"]

    deleted = member.post("/v1/privacy/delete", {"confirm": True})
    assert deleted.status_code == 200, deleted.text
    body = deleted.json()
    assert body["kind"] == "delete"
    # The member's own personal workspace had nobody else in it, so erasure took it away;
    # the workspace they were only a guest of survives without them.
    assert "ownedWorkspacesKept" not in body, "the old key claimed workspaces are kept verbatim"
    assert member.workspace_id in body["ownedWorkspacesDeleted"]
    assert body["ownedWorkspacesTransferred"] == []
    assert owner.workspace_id in body["sharedWorkspacesLeft"]

    after = member.get("/v1/auth/session")
    assert after.status_code == 401

    with owner.client.app.state.container.db.read() as conn:
        assert rows(conn, "SELECT COUNT(*) FROM app_user WHERE email = :e", e=member_email).scalar_one() == 0
        assert rows(conn, "SELECT COUNT(*) FROM membership WHERE user_id = :u", u=member.user_id).scalar_one() == 0
        assert rows(conn, "SELECT COUNT(*) FROM workspace WHERE id = :w", w=owner.workspace_id).scalar_one() == 1
        kind, state = rows(
            conn,
            "SELECT kind, state FROM privacy_request WHERE user_id = :u",
            u=member.user_id,
        ).one()
        assert kind == "delete"
        assert state == "completed"


def _publisher_id(acc) -> str:
    mine = acc.get("/v1/market/publishers/me").json()["publisher"]
    return mine["publisherId"]
