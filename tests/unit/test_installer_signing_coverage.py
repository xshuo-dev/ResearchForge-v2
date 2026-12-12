"""Coverage tests for Ed25519 installer signing helpers (previously 0%).

These exercise real cryptographic operations with generated keys — no mocks.
"""
from __future__ import annotations

import base64

import pytest

from runtime.security.installer_signing import (
    SigningError,
    _raw_private,
    _raw_public,
    canonical_manifest,
    new_signing_key,
    public_key_for,
    signature_matches,
    sign_payload,
)


class TestKeyHelpers:
    def test_raw_public_valid(self) -> None:
        _, pub = new_signing_key()
        assert len(_raw_public(pub)) == 32

    def test_raw_public_invalid_base64(self) -> None:
        with pytest.raises(SigningError, match="not valid base64"):
            _raw_public("!!!not-base64!!!")

    def test_raw_public_wrong_length(self) -> None:
        short = base64.b64encode(b"too short").decode()
        with pytest.raises(SigningError, match="32 bytes"):
            _raw_public(short)

    def test_raw_private_valid(self) -> None:
        priv, _ = new_signing_key()
        assert len(_raw_private(priv)) == 32

    def test_raw_private_invalid_base64(self) -> None:
        with pytest.raises(SigningError, match="not valid base64"):
            _raw_private("!!!")

    def test_raw_private_wrong_length(self) -> None:
        short = base64.b64encode(b"x").decode()
        with pytest.raises(SigningError, match="32 bytes"):
            _raw_private(short)

    def test_public_key_for_matches_generated(self) -> None:
        priv, pub = new_signing_key()
        assert public_key_for(priv) == pub


class TestManifest:
    def test_canonical_is_sorted_and_compact(self) -> None:
        result = canonical_manifest({"b": 2, "a": 1})
        assert result == b'{"a":1,"b":2}'

    def test_canonical_unicode(self) -> None:
        result = canonical_manifest({"name": "café"})
        assert "café".encode("utf-8") in result

    def test_canonical_order_independent(self) -> None:
        assert canonical_manifest({"a": 1, "b": 2}) == canonical_manifest({"b": 2, "a": 1})


class TestSignVerify:
    def test_sign_and_verify(self) -> None:
        priv, pub = new_signing_key()
        payload = canonical_manifest({"version": "1.0.0", "digest": "abc"})
        sig = sign_payload(priv, payload)
        assert signature_matches(pub, payload, sig) is True

    def test_verify_wrong_payload(self) -> None:
        priv, pub = new_signing_key()
        sig = sign_payload(priv, b"original")
        assert signature_matches(pub, b"tampered", sig) is False

    def test_verify_wrong_key(self) -> None:
        priv, _ = new_signing_key()
        _, other_pub = new_signing_key()
        sig = sign_payload(priv, b"data")
        assert signature_matches(other_pub, b"data", sig) is False

    def test_verify_bad_signature_base64(self) -> None:
        _, pub = new_signing_key()
        assert signature_matches(pub, b"data", "!!!") is False

    def test_verify_bad_public_key(self) -> None:
        priv, _ = new_signing_key()
        sig = sign_payload(priv, b"data")
        assert signature_matches("!!!", b"data", sig) is False

    def test_verify_wrong_signature_length(self) -> None:
        _, pub = new_signing_key()
        wrong_sig = base64.b64encode(b"short").decode()
        assert signature_matches(pub, b"data", wrong_sig) is False
