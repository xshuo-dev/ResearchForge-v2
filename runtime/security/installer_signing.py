"""P7-04: Ed25519 helpers shared by the updater and the installer manifests.

The private key never ships. Releases are signed on a build machine, and the application
only ever holds the public key, so a tampered manifest cannot be made to verify.
"""

from __future__ import annotations
import logging
import sys

import base64
import json
from typing import Any, Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)



_log = logging.getLogger(__name__)
class SigningError(ValueError):
    """A key or signature that cannot be used."""


def _raw_public(public_key: str) -> bytes:
    try:
        raw = base64.b64decode(public_key, validate=True)
    except Exception as error:  # noqa: BLE001 - any decode failure means "not a key"
        _log.debug("suppressed exception at %s:%d: %s", __name__, 30, sys.exc_info()[1])
        raise SigningError("the public key is not valid base64") from error
    if len(raw) != 32:
        raise SigningError("an Ed25519 public key is 32 bytes")
    return raw


def _raw_private(private_key: str) -> bytes:
    try:
        raw = base64.b64decode(private_key, validate=True)
    except Exception as error:  # noqa: BLE001  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
        _log.debug("suppressed exception at %s:%d: %s", __name__, 40, sys.exc_info()[1])
        raise SigningError("the private key is not valid base64") from error
    if len(raw) != 32:
        raise SigningError("an Ed25519 private key is 32 bytes")
    return raw


def public_key_for(private_key: str) -> str:
    key = Ed25519PrivateKey.from_private_bytes(_raw_private(private_key))
    raw = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return base64.b64encode(raw).decode("ascii")


def new_signing_key() -> tuple[str, str]:
    """Return (private_b64, public_b64) for a fresh release key."""

    key = Ed25519PrivateKey.generate()
    private_bytes = key.private_bytes(
        encoding=Encoding.Raw,
        format=PrivateFormat.Raw,
        encryption_algorithm=NoEncryption(),
    )
    public_bytes = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return (
        base64.b64encode(private_bytes).decode("ascii"),
        base64.b64encode(public_bytes).decode("ascii"),
    )


def canonical_manifest(payload: Mapping[str, Any]) -> bytes:
    """The exact bytes that get signed: sorted keys, no whitespace, UTF-8."""

    return json.dumps(dict(payload), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign_payload(private_key: str, payload: bytes) -> str:
    key = Ed25519PrivateKey.from_private_bytes(_raw_private(private_key))
    return base64.b64encode(key.sign(payload)).decode("ascii")


def signature_matches(public_key: str, payload: bytes, signature: str) -> bool:
    try:
        signature_bytes = base64.b64decode(signature, validate=True)
    except Exception:  # noqa: BLE001  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
        _log.debug("suppressed exception at %s:%d: %s", __name__, 83, sys.exc_info()[1])
        return False
    try:
        key = Ed25519PublicKey.from_public_bytes(_raw_public(public_key))
    except SigningError:
        return False
    try:
        key.verify(signature_bytes, payload)
    except InvalidSignature:
        return False
    return True
