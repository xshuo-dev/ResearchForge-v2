"""P7-04: signed update manifests.

An update is a manifest plus a detached Ed25519 signature. The updater accepts a release
only when the signature verifies against the shipped public key, the running version is
older, and the payload digest still matches what was signed. Anything else is refused with
a reason the UI can show, and nothing is written.
"""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from collections.abc import Sequence
from typing import Any, Mapping

from .security.installer_signing import (
    canonical_manifest,
    signature_matches,
)

MANIFEST_VERSION = 1
REQUIRED_FIELDS = ("version", "publishedAt", "digestSha256", "url", "notes", "channel")
CHANNELS = ("stable", "beta")


class UpdateError(ValueError):
    """An update that must not be installed."""


@dataclass(frozen=True)
class UpdateManifest:
    version: str
    published_at: str
    digest_sha256: str
    url: str
    notes: str
    channel: str
    version_code: int = 0
    min_supported_version: str = "0.1.0"
    manifest_version: int = MANIFEST_VERSION

    def describe(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "versionCode": self.version_code,
            "publishedAt": self.published_at,
            "digestSha256": self.digest_sha256,
            "url": self.url,
            "notes": self.notes,
            "channel": self.channel,
            "minSupportedVersion": self.min_supported_version,
            "manifestVersion": self.manifest_version,
        }


def parse_manifest(payload: Mapping[str, Any]) -> UpdateManifest:
    missing = [field for field in REQUIRED_FIELDS if field not in payload]
    if missing:
        raise UpdateError(f"manifest is missing {', '.join(missing)}")
    channel = str(payload["channel"])
    if channel not in CHANNELS:
        raise UpdateError(f"unknown channel {channel!r}")
    digest = str(payload["digestSha256"]).lower()
    if len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest):
        raise UpdateError("digestSha256 must be 64 lowercase hex characters")
    url = str(payload["url"])
    if not url.startswith("https://"):
        raise UpdateError("update packages must be fetched over https")
    version = str(payload["version"])
    parts = version.split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise UpdateError(f"version {version!r} is not major.minor.patch")
    return UpdateManifest(
        version=version,
        published_at=str(payload["publishedAt"]),
        digest_sha256=digest,
        url=url,
        notes=str(payload.get("notes", "")),
        channel=channel,
        version_code=int(payload.get("versionCode", 0)),
        min_supported_version=str(payload.get("minSupportedVersion", "0.1.0")),
        manifest_version=int(payload.get("manifestVersion", MANIFEST_VERSION)),
    )


def compare_versions(left: str, right: str) -> int:
    def parts(value: str) -> tuple[int, ...]:
        return tuple(int(piece) if piece.isdigit() else 0 for piece in value.split("."))

    a, b = parts(left), parts(right)
    width = max(len(a), len(b))
    a = a + (0,) * (width - len(a))
    b = b + (0,) * (width - len(b))
    return (a > b) - (a < b)


def verify_update(
    manifest: UpdateManifest,
    signature: str,
    *,
    public_key: str | None = None,
    public_keys: Sequence[str] = (),
    current_version: str,
    payload: bytes | None = None,
) -> dict[str, Any]:
    """Accept or refuse a signed manifest. Returns a verdict, never a side effect.

    ``public_keys`` exists so a key rotation does not brick installed copies: during a
    rotation window a build ships the old and the new key, and either one may have signed
    the release. A single ``public_key`` remains supported for the common case.
    """

    candidates = tuple(public_keys) or ((public_key,) if public_key else ())
    if not candidates:
        raise UpdateError("no signing key was supplied")
    canonical = canonical_manifest(manifest.describe())
    matched = None
    for candidate in candidates:
        if signature_matches(candidate, canonical, signature):
            matched = candidate
            break
    if matched is None:
        raise UpdateError("the manifest signature does not verify against the shipped key")
    if manifest.manifest_version > MANIFEST_VERSION:
        raise UpdateError(
            f"the manifest needs updater v{manifest.manifest_version}; this build understands v{MANIFEST_VERSION}"
        )
    if compare_versions(manifest.version, current_version) <= 0:
        raise UpdateError(f"{manifest.version} is not newer than the running {current_version}")
    if compare_versions(manifest.min_supported_version, current_version) > 0:
        raise UpdateError(
            f"{manifest.version} needs at least {manifest.min_supported_version}; this build is {current_version}"
        )
    if payload is not None:
        digest = hashlib.sha256(payload).hexdigest()
        if digest != manifest.digest_sha256:
            raise UpdateError("the downloaded package does not match the signed digest")
    return {
        "ok": True,
        "fromVersion": current_version,
        "toVersion": manifest.version,
        "channel": manifest.channel,
        "bytes": len(payload) if payload is not None else None,
        "digestSha256": manifest.digest_sha256,
        "signingKeyFingerprint": hashlib.sha256(base64.b64decode(matched)).hexdigest()[:16],
        "keyCount": len(candidates),
    }


def sign_manifest(manifest: UpdateManifest, private_key: str) -> str:
    from .security.installer_signing import sign_payload

    return sign_payload(private_key, canonical_manifest(manifest.describe()))


def manifest_to_json(manifest: UpdateManifest) -> str:
    return json.dumps(manifest.describe(), ensure_ascii=False, indent=2, sort_keys=True)
