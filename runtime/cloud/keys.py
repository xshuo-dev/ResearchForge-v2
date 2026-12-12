"""Key rotation and log redaction for the control plane (P7-10).

Two separate promises live here:

* **rotation** - the master key can be replaced without losing the data that was
  encrypted under the previous one. A `KeyRing` always writes with the newest key and
  reads with any retained key, so rotation is a two-step operation: keep both keys,
  re-encrypt, then drop the old key.
* **redaction** - nothing that reaches a log line may contain a credential, a session
  token or a user's email address. The filter is installed on the logging pipeline, so
  it applies to third-party loggers too, not just to our own calls.

Neither of these is a substitute for not logging secrets in the first place: tests
assert the round trip, they do not assert that someone remembered to call a function.
"""

from __future__ import annotations
import sys

import hashlib
import logging
import re
from dataclasses import dataclass, field

from .security import SecurityError, Sealer, now

#: Patterns that must never survive into a log line, in order of specificity.
REDACTION_PATTERNS = (
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"), "[redacted-api-key]"),
    (re.compile(r"\brf_[A-Za-z0-9_\-]{8,}"), "[redacted-token]"),
    (re.compile(r"\bsbx_[A-Za-z0-9]{8,}"), "[redacted-checkout]"),
    (re.compile(r"\bv1\.[A-Za-z0-9+/=_\-]{8,}"), "[redacted-ciphertext]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{8,}", re.I), "Bearer [redacted]"),
    (re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), "[redacted-email]"),
    (re.compile(r"\bscrypt\$\d+\$\d+\$\d+\$[^\s\"']+"), "[redacted-hash]"),
    # `password=hunter2` style pairs survive every pattern above, because the value itself
    # looks like an ordinary word. The key names what follows, so redact by key.
    (
        re.compile(
            r"(?i)\b(password|passwd|secret|token|api[_-]?key|apikey|authorization|csrf)\b\s*[=:]\s*[^\s\"',;]+"
        ),
        r"\1=[redacted]",
    ),
)

PLACEHOLDER_KEYS = {"password", "secret", "token", "api_key", "apikey", "authorization", "cookie", "csrf"}



_log = logging.getLogger(__name__)
def redact_text(value: str, *, extra: tuple[str, ...] = ()) -> str:
    """Remove credentials and identifiers from free text."""

    text = value
    for secret in extra:
        if secret:
            text = text.replace(secret, "[redacted-secret]")
    for pattern, replacement in REDACTION_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def redact_mapping(payload: dict) -> dict:
    """Recursively drop secret values while keeping the shape of the record."""

    def walk(value):
        if isinstance(value, dict):
            return {
                key: ("[redacted]" if str(key).lower() in PLACEHOLDER_KEYS else walk(item))
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [walk(item) for item in value]
        if isinstance(value, str):
            return redact_text(value)
        return value

    return walk(payload)


class RedactionFilter(logging.Filter):
    """Scrub credentials out of every record that passes through the logger tree."""

    def __init__(self, *, extra: tuple[str, ...] = ()) -> None:
        super().__init__()
        self.extra = extra
        self.count = 0

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003 - logging API
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - a broken format string is not our problem  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            _log.debug("suppressed exception at %s:%d: %s", __name__, 89, sys.exc_info()[1])
            message = str(record.msg)
        cleaned = redact_text(message, extra=self.extra)
        if cleaned != message:
            self.count += 1
            record.msg = cleaned
            record.args = ()
        if isinstance(getattr(record, "detail", None), dict):
            record.detail = redact_mapping(record.detail)
        return True


def install_redaction(logger: logging.Logger | None = None, *, extra: tuple[str, ...] = ()) -> RedactionFilter:
    """Attach the filter to a logger (root by default) and return it for assertions."""

    target = logger or logging.getLogger()
    guard = RedactionFilter(extra=extra)
    target.addFilter(guard)
    for handler in target.handlers:
        handler.addFilter(guard)
    return guard


@dataclass
class KeyMaterial:
    """One decryption key plus the identifier that gets written into new ciphertext."""

    identifier: str
    key: bytes = field(repr=False)
    created_at: str = field(default_factory=now)

    @classmethod
    def derive(cls, master_key: bytes) -> "KeyMaterial":
        if len(master_key) < 32:
            raise SecurityError("a master key must be at least 32 bytes")
        identifier = hashlib.sha256(master_key).hexdigest()[:12]
        return cls(identifier=identifier, key=master_key)


class KeyRing:
    """Newest key writes, every retained key reads.

    Ciphertext format is ``v1.<identifier>.<nonce>.<ciphertext>``. The identifier is a
    hash prefix, not secret material: it exists so a rotation can decrypt old rows
    without trying every key, and so a retired key is detectable rather than silent.
    """

    def __init__(self, master_keys: list[bytes] | tuple[bytes, ...]) -> None:
        if not master_keys:
            raise SecurityError("a key ring needs at least one key")
        self.materials = [KeyMaterial.derive(key) for key in master_keys]
        self._sealers = {material.identifier: Sealer(key=material.key) for material in self.materials}

    # -- identity ---------------------------------------------------------------
    @property
    def current(self) -> KeyMaterial:
        return self.materials[0]

    def describe(self) -> dict:
        """Only identifiers and counts: key bytes never leave the process."""

        return {
            "current": self.current.identifier,
            "retained": [material.identifier for material in self.materials[1:]],
            "count": len(self.materials),
            "format": "v1.<keyId>.<nonce>.<ciphertext>",
        }

    # -- crypto -----------------------------------------------------------------
    def seal(self, plaintext: str) -> str:
        token = self._sealers[self.current.identifier].seal(plaintext)
        body = token.split(".", 1)[1] if token.startswith("v1.") else token
        return f"v1.{self.current.identifier}.{body}"

    def open(self, token: str) -> str:
        parts = str(token).split(".")
        if len(parts) < 4 or parts[0] != "v1":
            raise SecurityError("ciphertext is not in the key-ring format")
        identifier = parts[1]
        sealer = self._sealers.get(identifier)
        if sealer is None:
            raise SecurityError(
                "ciphertext was written with a key that is no longer retained; restore that key to read it"
            )
        inner = "v1." + ".".join(parts[2:])
        return sealer.open(inner)

    def rotate(self, new_master_key: bytes) -> "KeyRing":
        """Return a new ring with *new_master_key* on top and the old keys retained."""

        material = KeyMaterial.derive(new_master_key)
        if any(existing.identifier == material.identifier for existing in self.materials):
            raise SecurityError("the new key is already on this ring")
        return KeyRing([new_master_key, *(item.key for item in self.materials)])

    def reencrypt(self, tokens: list[str]) -> list[str]:
        """Decrypt with whatever key wrote each token, re-seal with the current key."""

        return [self.seal(self.open(token)) for token in tokens]

    def needs_reencryption(self, token: str) -> bool:
        parts = str(token).split(".")
        return len(parts) >= 2 and parts[0] == "v1" and parts[1] != self.current.identifier
