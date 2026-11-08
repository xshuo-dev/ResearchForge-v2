"""P7-10: rotation keeps old ciphertext readable, redaction keeps secrets out of logs.

Both tests exercise the real primitives the control plane uses; neither mocks crypto.
"""

from __future__ import annotations

import base64
import logging

import pytest

from runtime.cloud.keys import (
    KeyRing,
    install_redaction,
    redact_mapping,
    redact_text,
)
from runtime.cloud.security import SecurityError
from runtime.cloud.settings import generate_master_key


def _master(seed: str) -> bytes:
    return (seed * 32).encode("ascii")[:32]


def test_a_rotated_ring_still_reads_what_the_old_key_wrote():
    first = KeyRing([_master("a")])
    token = first.seal("byok key material")

    rotated = first.rotate(_master("b"))
    assert rotated.current.identifier != first.current.identifier
    assert rotated.open(token) == "byok key material"
    assert rotated.needs_reencryption(token) is True


def test_dropping_the_old_key_loses_access_on_purpose():
    first = KeyRing([_master("a")])
    token = first.seal("session token")
    rotated = first.rotate(_master("b"))
    dropped = KeyRing([_master("b")])
    with pytest.raises(SecurityError) as refused:
        dropped.open(token)
    assert "no longer retained" in str(refused.value)

    reencrypted = rotated.reencrypt([token])[0]
    assert dropped.open(reencrypted) == "session token"
    assert rotated.needs_reencryption(reencrypted) is False


def test_the_ring_describes_itself_without_leaking_key_bytes():
    ring = KeyRing([_master("a"), _master("b")])
    described = ring.describe()
    assert described["count"] == 2
    assert described["current"] == ring.current.identifier
    assert len(described["retained"]) == 1
    serialised = str(described)
    assert base64.b64encode(_master("a")).decode() not in serialised
    assert _master("a").hex() not in serialised


def test_a_tampered_ciphertext_is_refused():
    ring = KeyRing([_master("a")])
    token = ring.seal("value")
    head, key_id, nonce, body = token.split(".")
    flipped = body[:-4] + ("AAAA" if not body.endswith("AAAA") else "BBBB")
    with pytest.raises(SecurityError):
        ring.open(".".join((head, key_id, nonce, flipped)))


def test_rotating_to_the_same_key_is_refused():
    ring = KeyRing([_master("a")])
    with pytest.raises(SecurityError):
        ring.rotate(_master("a"))


def test_short_master_keys_are_refused():
    with pytest.raises(SecurityError):
        KeyRing([b"tooshort"])
    assert len(base64.b64decode(generate_master_key())) == 32


def test_log_lines_never_carry_credentials():
    guard = install_redaction()
    logger = logging.getLogger("rf.test.redaction")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    records: list[str] = []

    class _Collector(logging.Handler):
        def emit(self, record):  # noqa: D401 - logging API
            records.append(record.getMessage())

    handler = _Collector()
    logger.addHandler(handler)
    handler.addFilter(guard)
    logger.addFilter(guard)

    logger.info(
        "login failed for analyst@example.test with key sk-abcdef123456 and token rf_abcdefghijklmnop"
    )
    logger.info("ciphertext v1.abcdefghij.nonce.body was stored")
    logger.info("password=correct horse battery")

    assert len(records) == 3
    joined = " | ".join(records)
    for forbidden in ("analyst@example.test", "sk-abcdef123456", "rf_abcdefghijklmnop", "v1.abcdefghij"):
        assert forbidden not in joined
    assert guard.count >= 3
    assert "[redacted-email]" in joined


def test_structured_details_are_scrubbed_too():
    cleaned = redact_mapping(
        {
            "email": "a@b.test",
            "api_key": "sk-1234567890ab",
            "nested": {"Authorization": "Bearer abcdefghijkl", "count": 3},
            "list": ["sk-zzzzzzzzzzzz1", {"token": "rf_aaaaaaaaaaaa"}],
        }
    )
    assert cleaned["email"] == "[redacted-email]"
    assert cleaned["api_key"] == "[redacted]"
    assert cleaned["nested"]["Authorization"] == "[redacted]"
    assert cleaned["nested"]["count"] == 3
    assert cleaned["list"][0].startswith("[redacted")
    assert cleaned["list"][1]["token"] == "[redacted]"


def test_redaction_is_idempotent_and_handles_plain_text():
    once = redact_text("contact analyst@example.test now")
    twice = redact_text(once)
    assert once == twice == "contact [redacted-email] now"
    assert redact_text("no secrets here") == "no secrets here"


def test_extra_secrets_can_be_registered_at_runtime():
    token = "peer-" + "x" * 20
    assert token in redact_text(f"paired with {token}")
    assert token not in redact_text(f"paired with {token}", extra=(token,))
