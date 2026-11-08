"""P7-11: the data lifecycle, exercised end to end instead of asserted in prose.

The question this file answers: if a user asks for their data, exports it, deletes the
account, or restores a backup taken yesterday, what actually happens to the bytes?
"""

from __future__ import annotations

import json
import pathlib
import uuid

import pytest

from runtime.cloud import backup, pg
from runtime.cloud.db import engine_for, migrate
from runtime.cloud.store import Database
from runtime.billing.ledger import CreditLedger
from runtime.billing.usage import UsageAccounting
from tests.cloud.support import login, new_public_key, rows


def _pair(acc, name: str = "laptop") -> str:
    public, _private = new_public_key()
    started = acc.post("/v1/devices/pairing", {"workspaceId": acc.workspace_id, "deviceName": name, "publicKey": public})
    assert started.status_code == 200, started.text
    completed = acc.post("/v1/devices/pairing/complete", {"code": started.json()["code"], "workspaceId": acc.workspace_id})
    assert completed.status_code == 200, completed.text
    return completed.json()["deviceId"]


def _seed_usage(acc, db) -> tuple[int, int]:
    from runtime.billing.pricing import PricingRegistry

    ledger = CreditLedger(db)
    ledger.grant(workspace_id=acc.workspace_id, credits=5000, reason="test grant", idempotency_key="seed-p711")
    pricing = PricingRegistry(db)
    usage = UsageAccounting(db, ledger=ledger, pricing=pricing)
    hold = usage.reserve(workspace_id=acc.workspace_id, request_id="req_p711", model="deepseek-flash")
    usage.settle(request_id=hold["requestId"], prompt_tokens=1000, completion_tokens=500)
    with db.begin() as conn:
        entries = int(rows(conn, "SELECT count(*) FROM credit_entry WHERE workspace_id = :w", w=acc.workspace_id).scalar())
        used = int(rows(conn, "SELECT count(*) FROM model_usage WHERE workspace_id = :w", w=acc.workspace_id).scalar())
    return entries, used


def test_an_export_is_a_real_file_without_secrets(account):
    user = account("export@corp.test")
    _pair(user)
    response = user.post("/v1/privacy/export")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["excludes"]
    path = pathlib.Path(body["artifact"])
    assert path.is_file(), path
    artifact = json.loads(path.read_text(encoding="utf-8"))
    assert set(artifact) >= {"user", "memberships", "devices", "sessions", "excludes"}
    assert artifact["excludes"] == body["excludes"]
    text = path.read_text(encoding="utf-8")
    assert "scrypt$" not in text
    assert len(artifact["devices"]) == 1


def test_deletion_removes_the_user_and_keeps_a_shared_workspace(account, other_client, db):
    owner = account("delete-owner@corp.test")
    registered = other_client.post("/v1/auth/register", json={"email": "guest2@corp.test", "password": "correct horse battery"})
    assert registered.status_code == 202, registered.text
    second = login(other_client, "guest2@corp.test")
    joined = owner.post(f"/v1/workspaces/{owner.workspace_id}/members", {"userId": second.user_id, "role": "member"})
    assert joined.status_code == 200, joined.text

    refused = owner.post("/v1/privacy/delete", {"confirm": False})
    assert refused.status_code == 400 and "nothing was deleted" in refused.text

    accepted = owner.post("/v1/privacy/delete", {"confirm": True})
    assert accepted.status_code == 200, accepted.text
    outcome = accepted.json()
    assert outcome["kind"] == "delete" and outcome["state"] == "completed"
    assert outcome["ownedWorkspacesTransferred"] or outcome["ownedWorkspacesDeleted"]

    with db.begin() as conn:
        assert rows(conn, "SELECT 1 FROM app_user WHERE email_key = :k", k="delete-owner@corp.test").fetchall() == []
        survivor = rows(conn, "SELECT owner_id FROM workspace WHERE id = :w", w=owner.workspace_id).fetchall()
        assert survivor, "a workspace with another member must not be deleted"
        assert str(survivor[0][0]) == second.user_id
        roles_ = rows(conn, "SELECT user_id, role FROM membership WHERE workspace_id = :w", w=owner.workspace_id).fetchall()
        assert [(str(u), r) for u, r in roles_] == [(second.user_id, "owner")]


def test_retention_policy_is_reported(account):
    user = account("retention@corp.test")
    assert user.post("/v1/privacy/export").status_code == 200
    policy = user.get("/v1/privacy/retention")
    assert policy.status_code == 200
    body = policy.json()
    assert body, "the retention endpoint must say what it keeps"


def test_a_backup_restores_into_a_fresh_database(account, settings, scratch, db):
    """dump -> restore into a second database -> the account and its ledger come back."""

    user = account("restore@corp.test")
    entries, used = _seed_usage(user, db)

    from runtime.cloud.backup import missing_tables

    assert missing_tables(db) == [], "every migrated table must be in the backup"

    target = pathlib.Path(scratch) / "backup.rfb"
    written = backup.dump(settings.database_url, target, master_key=settings.master_key)
    assert written["total"] > 0 and target.is_file()
    assert target.is_file() and target.stat().st_size > 100
    assert b"restore@corp.test" not in target.read_bytes(), "the backup must be sealed"

    root = pathlib.Path(scratch) / "pgsrv_restore"
    fresh_name = "rf_restore_" + uuid.uuid4().hex[:8]
    pg.ensure_postgres(root, shared=True)
    fresh_url = pg.sqlalchemy_url(root, shared=True)
    admin = engine_for(fresh_url, pool_size=1, max_overflow=0)
    try:
        with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.exec_driver_sql(f'CREATE DATABASE "{fresh_name}"')
    finally:
        admin.dispose()

    new_url = fresh_url.rsplit("/", 1)[0] + "/" + fresh_name
    migrate(new_url)
    restored = backup.restore(new_url, target, master_key=settings.master_key)
    assert restored["total"] == written["total"]

    check = Database(new_url, pool_size=1, max_overflow=0)
    try:
        with check.begin() as conn:
            assert rows(conn, "SELECT id FROM app_user WHERE email_key = :k", k="restore@corp.test").fetchall()
            back_entries = int(rows(conn, "SELECT count(*) FROM credit_entry WHERE workspace_id = :w", w=user.workspace_id).scalar())
            back_usage = int(rows(conn, "SELECT count(*) FROM model_usage WHERE workspace_id = :w", w=user.workspace_id).scalar())
        assert (back_entries, back_usage) == (entries, used)
    finally:
        check.close()


def test_a_tampered_backup_is_refused(account, settings, scratch):
    user = account("tamper@corp.test")
    _pair(user)
    target = pathlib.Path(scratch) / "tampered.rfb"
    backup.dump(settings.database_url, target, master_key=settings.master_key)
    raw = bytearray(target.read_bytes())
    raw[-1] ^= 0xFF
    target.write_bytes(bytes(raw))
    with pytest.raises(backup.BackupError):
        backup.load(target, master_key=settings.master_key)


def test_a_backup_written_under_an_old_key_cannot_be_read_with_the_new_one(account, settings, scratch):
    user = account("rotate@corp.test")
    _pair(user)
    target = pathlib.Path(scratch) / "old-key.rfb"
    backup.dump(settings.database_url, target, master_key=settings.master_key)
    other_key = __import__("secrets").token_bytes(32)
    with pytest.raises(backup.BackupError):
        backup.load(target, master_key=other_key)
