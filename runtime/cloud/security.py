"""Password hashing, tokens and master-key encryption for the control plane.

Choices and why:
* **scrypt (stdlib)** for passwords - no extra dependency, memory-hard, and the
  parameters are recorded in the hash string so a future upgrade can rehash on login.
* **sha256 of a 32-byte random token** for session tokens - the database never stores
  a usable token, only its hash, so a database dump cannot be replayed.
* **AES-GCM via `cryptography`** for BYOK keys and object metadata that must be
  reversible; the nonce is random per record and stored with the ciphertext.
* **Ed25519** for device identity; the server only ever stores the public key.
"""

from __future__ import annotations
import logging
import sys

import base64
import hashlib
import hmac
import os
import secrets
import time
from dataclasses import dataclass
from typing import Tuple

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives import serialization

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_MAXMEM = 64 * 1024 * 1024
TOKEN_BYTES = 32



_log = logging.getLogger(__name__)
class SecurityError(RuntimeError):
    pass


# -- passwords ------------------------------------------------------------
def hash_password(password: str, *, salt: bytes | None = None) -> str:
    if not password or len(password) < 10:
        raise SecurityError("password must be at least 10 characters")
    if len(password) > 512:
        raise SecurityError("password is too long")
    salt = salt or os.urandom(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, maxmem=SCRYPT_MAXMEM
    )
    return "scrypt${}${}${}${}${}".format(
        SCRYPT_N,
        SCRYPT_R,
        SCRYPT_P,
        base64.b64encode(salt).decode(),
        base64.b64encode(digest).decode(),
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, digest_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n),
            r=int(r),
            p=int(p),
            maxmem=SCRYPT_MAXMEM,
        )
    except Exception:  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
        _log.debug("suppressed exception at %s:%d: %s", __name__, 73, sys.exc_info()[1])
        return False
    return hmac.compare_digest(actual, expected)


# -- tokens ---------------------------------------------------------------
def new_token(nbytes: int = TOKEN_BYTES) -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(nbytes)).decode().rstrip("=")


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_csrf_token() -> str:
    return secrets.token_urlsafe(24)


def constant_time_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


# -- symmetric encryption (BYOK, object tokens) ---------------------------
@dataclass(frozen=True)
class Sealer:
    """AES-GCM with a 32-byte master key; output is `v1.<b64 nonce>.<b64 ct>`."""

    key: bytes

    def __post_init__(self) -> None:
        if len(self.key) < 32:
            raise SecurityError("master key must be at least 32 bytes")

    def seal(self, plaintext: str) -> str:
        nonce = os.urandom(12)
        ciphertext = AESGCM(self.key[:32]).encrypt(nonce, plaintext.encode("utf-8"), b"rf-cloud")
        return "v1.{}.{}".format(
            base64.urlsafe_b64encode(nonce).decode(), base64.urlsafe_b64encode(ciphertext).decode()
        )

    def open(self, sealed: str) -> str:
        try:
            version, nonce_b64, ct_b64 = sealed.split(".")
        except ValueError as exc:
            raise SecurityError("sealed value is malformed") from exc
        if version != "v1":
            raise SecurityError(f"unsupported sealed version {version!r}")
        try:
            plaintext = AESGCM(self.key[:32]).decrypt(
                base64.urlsafe_b64decode(nonce_b64),
                base64.urlsafe_b64decode(ct_b64),
                b"rf-cloud",
            )
        except Exception as exc:  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            # A wrong key or a flipped byte must look the same to the caller.
            _log.debug("suppressed exception at %s:%d: %s", __name__, 126, sys.exc_info()[1])
            raise SecurityError("sealed value failed authentication") from exc
        try:
            return plaintext.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SecurityError("sealed value is not UTF-8") from exc

    def seal_bytes(self, data: bytes) -> str:
        nonce = os.urandom(12)
        return "v1.{}.{}".format(
            base64.urlsafe_b64encode(nonce).decode(),
            base64.urlsafe_b64encode(AESGCM(self.key[:32]).encrypt(nonce, data, b"rf-cloud")).decode(),
        )

    def open_bytes(self, sealed: str) -> bytes:
        version, nonce_b64, ct_b64 = sealed.split(".")
        return AESGCM(self.key[:32]).decrypt(
            base64.urlsafe_b64decode(nonce_b64), base64.urlsafe_b64decode(ct_b64), b"rf-cloud"
        )


# -- device identity -----------------------------------------------------
def new_device_keypair() -> Tuple[str, str]:
    """Return (private_key_b64, public_key_b64) for a new Ed25519 device identity."""

    private = Ed25519PrivateKey.generate()
    private_b64 = base64.b64encode(
        private.private_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PrivateFormat.Raw,
            encryption_algorithm=serialization.NoEncryption(),
        )
    ).decode()
    public_b64 = base64.b64encode(device_fingerprint_bytes(private.public_key())).decode()
    return private_b64, public_b64


def device_fingerprint_bytes(public_key: Ed25519PublicKey) -> bytes:
    """Stable 32-byte public key material (used for fingerprints)."""

    return public_key.public_bytes(
        encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw
    )


def fingerprint(public_key_b64: str) -> str:
    raw = base64.b64decode(public_key_b64)
    return hashlib.sha256(raw).hexdigest()[:32]


def sign(private_key_b64: str, message: bytes) -> str:
    private = Ed25519PrivateKey.from_private_bytes(base64.b64decode(private_key_b64))
    return base64.b64encode(private.sign(message)).decode()


def verify(public_key_b64: str, message: bytes, signature_b64: str) -> bool:
    try:
        public = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64))
        public.verify(base64.b64decode(signature_b64), message)
        return True
    except Exception:  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
        _log.debug("suppressed exception at %s:%d: %s", __name__, 187, sys.exc_info()[1])
        return False


# -- small helpers -------------------------------------------------------
def now() -> float:
    return time.time()


def iso(epoch: float) -> str:
    import datetime

    return datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).isoformat()
