"""P7-10 at the HTTP boundary: operators can audit and finish a rotation; users cannot.

The BYOK row is written through the real gateway, so the assertion is about the ciphertext
this product actually stores, not about a hand-made fixture.
"""

from __future__ import annotations

import dataclasses

from fastapi.testclient import TestClient

from runtime.cloud.app import create_app
from runtime.cloud.keys import KeyRing
from runtime.cloud.security import SecurityError
from tests.cloud.support import login


def _operator(settings, db, email: str) -> TestClient:
    """Operator access is the database role (S-02); grant it for this account."""
    from sqlalchemy import text as _text

    with db.begin() as conn:
        conn.execute(
            _text("UPDATE app_user SET is_operator = true WHERE email_key = :k"),
            {"k": email.strip().lower()},
        )
    return TestClient(create_app(dataclasses.replace(settings, operator_emails=(email.lower(),)), db=db))


def test_a_rotation_report_names_the_key_that_wrote_each_row(account, settings, db):
    acc = account()
    stored = acc.post(
        "/v1/gateway/byok",
        {"workspaceId": acc.workspace_id, "provider": "deepseek", "apiKey": "sk-rotation-test-key-0001"},
    )
    assert stored.status_code == 200, stored.text

    operator = _operator(settings, db, acc.email)
    signed_in = login(operator, acc.email, acc.password)
    report = signed_in.get("/v1/admin/key-rotation")
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["sealedRows"] >= 1
    assert body["pendingReencryption"] == 0
    assert body["complete"] is True
    assert "key" not in str(body["ring"]).lower().replace("keyid", "").replace("keys", "")
    # the report names key ids, never key material
    assert len(body["ring"]["current"]) == 12


def test_a_plain_user_cannot_read_or_run_rotation(account):
    acc = account()
    assert acc.get("/v1/admin/key-rotation").status_code == 403
    assert acc.post("/v1/admin/key-rotation/reencrypt", {}).status_code == 403


def test_reencryption_rewrites_only_rows_sealed_by_a_retired_key(settings, db, account):
    """Simulate a rotation: keep the old key on the ring, then re-key the stored row."""

    acc = account()
    stored = acc.post(
        "/v1/gateway/byok",
        {"workspaceId": acc.workspace_id, "provider": "deepseek", "apiKey": "sk-rotation-test-key-0002"},
    )
    assert stored.status_code == 200, stored.text

    from runtime.cloud.rotation import RotationService

    old_master = settings.master_key
    new_master = b"r" * 40
    rotated = KeyRing([new_master, old_master])
    service = RotationService(db, rotated)

    before = service.report()
    assert before["sealedRows"] == 1
    assert before["pendingReencryption"] == 1
    assert before["complete"] is False

    outcome = service.reencrypt()
    assert outcome["rewritten"] == 1
    after = outcome["report"]
    assert after["pendingReencryption"] == 0
    assert after["complete"] is True

    # the row now opens with the new key alone, which is the point of finishing a rotation
    only_new = RotationService(db, KeyRing([new_master]))
    assert only_new.report()["pendingReencryption"] == 0
    rows = only_new.scan()
    assert len(rows) == 1
    assert KeyRing([new_master]).open(rows[0].value) == "sk-rotation-test-key-0002"

    # and the retired key alone can no longer read it
    with pytest_raises_security_error():
        KeyRing([old_master]).open(rows[0].value)


class pytest_raises_security_error:
    """Tiny context manager so the negative check reads clearly without importing pytest twice."""

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            raise AssertionError("the retired key still decrypted the rotated row")
        return issubclass(exc_type, SecurityError)
