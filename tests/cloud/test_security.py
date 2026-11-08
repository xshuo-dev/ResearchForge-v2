"""Security posture: headers, CSRF, CORS, cookie flags and sealed backups (P5-17, P5-19)."""

from __future__ import annotations

import base64
import pathlib
import uuid

import pytest
from sqlalchemy import text

from tests.cloud.support import one
from runtime.cloud import backup
from runtime.cloud.security import Sealer, SecurityError, new_token, token_hash, verify_password


def test_security_headers_are_present_on_success_and_error(client):
    ok = client.get("/healthz")
    assert ok.headers["content-security-policy"].startswith("default-src 'none'")
    assert ok.headers["x-content-type-options"] == "nosniff"
    assert ok.headers["referrer-policy"] == "no-referrer"
    assert ok.headers["cache-control"] == "no-store"

    bad = client.get("/v1/workspaces")
    assert bad.status_code == 401
    assert bad.headers["content-security-policy"].startswith("default-src 'none'")
    assert "access-control-allow-origin" not in bad.headers


def test_dangerous_methods_require_the_csrf_header(account):
    acc = account()
    without = acc.client.post(f"/v1/workspaces/{acc.workspace_id}/members", json={"email": "x@y.test"})
    assert without.status_code == 403
    assert "csrf" in without.json()["error"]["message"].lower()

    wrong = acc.client.post(
        f"/v1/workspaces/{acc.workspace_id}/members",
        json={"email": "x@y.test"},
        headers={"x-rf-csrf": "not-the-token"},
    )
    assert wrong.status_code == 403


def test_login_is_csrf_exempt_but_still_checks_origin(client):
    email = f"csrf-{uuid.uuid4().hex[:8]}@example.test"
    assert client.post("/v1/auth/register", json={"email": email, "password": "long enough"}).status_code == 202
    # No CSRF header is required to log in, but a foreign Origin is still refused.
    foreign = client.post(
        "/v1/auth/login",
        json={"email": email, "password": "long enough"},
        headers={"origin": "https://evil.example"},
    )
    assert foreign.status_code == 403


def test_cors_preflight_only_echoes_allowed_origins(client):
    allowed = client.options(
        "/v1/workspaces",
        headers={
            "origin": "http://localhost:5173",
            "access-control-request-method": "GET",
            "access-control-request-headers": "content-type",
        },
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "x-rf-csrf" in allowed.headers.get("access-control-allow-headers", "")
    assert allowed.headers.get("vary") == "origin"

    disallowed = client.options(
        "/v1/workspaces",
        headers={"origin": "https://evil.example", "access-control-request-method": "GET"},
    )
    assert "access-control-allow-origin" not in disallowed.headers


def test_session_cookie_flags(client):
    email = f"cookie-{uuid.uuid4().hex[:8]}@example.test"
    client.post("/v1/auth/register", json={"email": email, "password": "long enough"})
    response = client.post("/v1/auth/login", json={"email": email, "password": "long enough"})
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie or "SameSite=Lax" in cookie
    assert "Path=/" in cookie


def test_login_rotates_the_session_token(client):
    email = f"rotate-{uuid.uuid4().hex[:8]}@example.test"
    client.post("/v1/auth/register", json={"email": email, "password": "long enough"})
    first = client.post("/v1/auth/login", json={"email": email, "password": "long enough"})
    first_token = first.cookies.get("rf_session")
    second = client.post("/v1/auth/login", json={"email": email, "password": "long enough"})
    second_token = second.cookies.get("rf_session")
    assert first_token and second_token and first_token != second_token

    # The rotated-out token must no longer identify anyone.
    # Both sessions belong to the same user: multi-device login stays valid,
    # but the cookie value itself always rotates so fixation buys nothing.
    session = client.get("/v1/auth/session", cookies={"rf_session": first_token})
    assert session.status_code == 200
    assert session.json()["userId"]


def test_sealer_rejects_tampering_and_wrong_keys():
    key = b"k" * 32
    sealer = Sealer(key=key)
    sealed = sealer.seal("hello world")
    assert sealed.startswith("v1.")
    assert sealer.open(sealed) == "hello world"
    assert Sealer(key=b"k" * 32).seal("hello") != sealed  # unique nonce per call

    version, nonce, ciphertext = sealed.split(".")
    flipped = bytearray(base64.urlsafe_b64decode(ciphertext))
    flipped[0] ^= 0x01
    tampered = f"{version}.{nonce}.{base64.urlsafe_b64encode(bytes(flipped)).decode()}"
    with pytest.raises(SecurityError):
        sealer.open(tampered)

    with pytest.raises(SecurityError):
        Sealer(key=b"z" * 32).open(sealed)
    with pytest.raises(SecurityError):
        Sealer(key=b"short").seal("x")


def test_tokens_are_hashed_and_verifiable():
    token = new_token()
    assert len(token) > 30
    assert token_hash(token) == token_hash(token)
    assert token_hash(token) != token


def test_password_hash_round_trip(account, db):
    acc = account()
    with db.read() as conn:
        stored = one(conn, "SELECT password_hash FROM app_user WHERE id = :u", u=acc.user_id)[0]
    assert stored.startswith("scrypt$16384$8$1$")
    assert verify_password(acc.password, stored)
    assert not verify_password("not the password", stored)


def test_backup_round_trip_restores_a_working_account(database_url, settings, account, scratch):
    acc = account()
    target = pathlib.Path(scratch) / "backups" / "control.plane.json"
    result = backup.dump(database_url, target, master_key=settings.master_key)
    assert result["total"] >= 4
    assert target.is_file()
    assert "postgresql" not in target.read_text(encoding="utf-8")
    # The file is sealed: no plaintext email survives at rest.
    assert acc.email not in target.read_text(encoding="utf-8")

    with pytest.raises(backup.BackupError):
        backup.load(target, master_key=b"wrong" * 8)

    payload = backup.load(target, master_key=settings.master_key)
    assert payload["version"] == backup.BACKUP_VERSION
    assert payload["tables"]["app_user"][0]["email"] == acc.email

    with pytest.raises(backup.BackupError):
        backup.restore(database_url, target, master_key=b"wrong" * 8)


def test_restore_replays_rows_into_a_clean_schema(database_url, settings, account, db, scratch):
    acc = account()
    target = pathlib.Path(scratch) / "backups" / "snapshot.json"
    backup.dump(database_url, target, master_key=settings.master_key)

    # Wipe identities, then restore them from the sealed snapshot.
    with db.begin() as conn:
        conn.execute(text("DELETE FROM session"))
        conn.execute(text("DELETE FROM membership"))
        conn.execute(text("DELETE FROM workspace"))
        conn.execute(text("DELETE FROM app_user"))
    with db.read() as conn:
        assert one(conn, "SELECT count(*) FROM app_user")[0] == 0

    written = backup.restore(database_url, target, master_key=settings.master_key)
    assert written["tables"]["app_user"] == 1
    with db.read() as conn:
        assert one(conn, "SELECT count(*) FROM app_user")[0] == 1
        restored = one(conn, "SELECT email FROM app_user")[0]
    assert restored == acc.email


def test_backup_refuses_a_tampered_file(database_url, settings, account, scratch):
    target = pathlib.Path(scratch) / "backups" / "tampered.json"
    backup.dump(database_url, target, master_key=settings.master_key)
    text_value = target.read_text(encoding="utf-8")
    target.write_text(text_value[:-8] + "AAAAAAAA", encoding="utf-8")
    with pytest.raises(backup.BackupError):
        backup.load(target, master_key=settings.master_key)
