"""P2-14: credentials live in a DPAPI blob and every sink is redacted.

The blob is real: Windows CryptProtectData encrypts it for the current user, and the tests
prove the ciphertext does not contain the secret, that the round trip works after a reopen,
and that the redaction helpers scrub logs, events and environment dumps.
"""

from __future__ import annotations

import json
import sys

import pytest

from runtime.security.secrets import (
    REDACTED,
    SecretError,
    SecretStore,
    describe_blob,
    dumps_redacted,
    redact_environment,
)

SECRET = "sk-test-0123456789abcdef0123456789"
SERVER = "mcp.files"


requires_windows = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows DPAPI credential store"
)


@pytest.fixture()
def store(scratch):
    from runtime.sidecar.store import Store

    keeper = Store(scratch / "rf.db")
    try:
        yield keeper
    finally:
        keeper.close()


@requires_windows
def test_put_and_get_round_trip_through_windows_dpapi(store):
    secrets = SecretStore(store)
    secrets.put(SERVER, "DEEPSEEK_API_KEY", SECRET)
    blob = store.get_setting(f"secret.{SERVER}.DEEPSEEK_API_KEY")
    assert blob and blob != SECRET
    assert SECRET not in blob  # ciphertext, not plaintext
    assert describe_blob(blob)["valid"] is True
    assert secrets.get(SERVER, "DEEPSEEK_API_KEY") == SECRET
    assert secrets.names(SERVER) == ["DEEPSEEK_API_KEY"]


@requires_windows
def test_secret_survives_a_reopen(store):
    SecretStore(store).put(SERVER, "MCP_TOKEN", SECRET)
    reopened = SecretStore(store)
    assert reopened.get(SERVER, "MCP_TOKEN") == SECRET


def test_short_secret_is_refused(store):
    with pytest.raises(SecretError):
        SecretStore(store).put(SERVER, "TINY", "ab")


@requires_windows
def test_describe_blob_never_reveals_the_value(store):
    secrets = SecretStore(store)
    secrets.put(SERVER, "DEEPSEEK_API_KEY", SECRET)
    info = describe_blob(store.get_setting(f"secret.{SERVER}.DEEPSEEK_API_KEY"))
    assert SECRET not in json.dumps(info)
    assert info["bytes"] > 0


@requires_windows
def test_redact_scrubs_text_and_json(store):
    secrets = SecretStore(store)
    secrets.put(SERVER, "DEEPSEEK_API_KEY", SECRET)
    assert SECRET not in secrets.redact(f"Authorization: Bearer {SECRET} failed")
    blob = json.dumps({"url": "https://api.deepseek.com", "key": SECRET}, ensure_ascii=False)
    redacted = secrets.redact(blob)
    assert SECRET not in redacted
    assert "api.deepseek.com" in redacted
    assert REDACTED in redacted


def test_redact_leaves_short_values_alone(store):
    secrets = SecretStore(store)
    secrets.register("ab")
    # A two character value must not shred the document.
    assert secrets.redact("about") == "about"


@requires_windows
def test_forget_removes_the_secret(store):
    secrets = SecretStore(store)
    secrets.put(SERVER, "DEEPSEEK_API_KEY", SECRET)
    assert secrets.forget(SERVER, "DEEPSEEK_API_KEY") is True
    assert secrets.get(SERVER, "DEEPSEEK_API_KEY") is None
    assert secrets.forget(SERVER, "DEEPSEEK_API_KEY") is False


def test_missing_secret_returns_none(store):
    assert SecretStore(store).get(SERVER, "NOPE") is None


def test_environment_redaction_masks_by_name_and_value():
    env = {"PATH": "C:/Windows", "DEEPSEEK_API_KEY": SECRET, "OTHER": "plain"}
    cleaned = redact_environment(env, [SECRET])
    assert cleaned["DEEPSEEK_API_KEY"] == REDACTED
    assert cleaned["PATH"] == "C:/Windows"
    assert cleaned["OTHER"] == "plain"
    # A registered value under an innocent name is masked by value, not by name.
    assert redact_environment({"PLAIN": SECRET}, [SECRET])["PLAIN"] == REDACTED
    # An unknown value with an innocent name is left alone (no over-redaction).
    assert redact_environment({"PLAIN": "ordinary"})["PLAIN"] == "ordinary"


def test_dumps_redacted_covers_nested_payloads():
    payload = {"event": {"payload": {"headers": {"authorization": SECRET}}}}
    text = dumps_redacted(payload, [SECRET])
    assert SECRET not in text
    assert json.loads(text)["event"]["payload"]["headers"]["authorization"] == REDACTED


@requires_windows
def test_audit_trail_records_actions_without_values(store):
    secrets = SecretStore(store)
    secrets.put(SERVER, "DEEPSEEK_API_KEY", SECRET)
    secrets.forget(SERVER, "DEEPSEEK_API_KEY")
    rows = store.audit_tail(10)
    text = json.dumps(rows, ensure_ascii=False, default=str)
    assert "secret_stored" in text
    assert "secret_forgotten" in text
    assert SECRET not in text
