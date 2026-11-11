"""P7-04: only a correctly signed, newer, digest-matching release may be installed."""

from __future__ import annotations

import hashlib
import json
import pathlib

import pytest

from runtime.security.installer_signing import new_signing_key, public_key_for
from runtime.updater import (
    UpdateError,
    compare_versions,
    manifest_to_json,
    parse_manifest,
    sign_manifest,
    verify_update,
)

PAYLOAD = b"researchforge-desktop-0.2.0.msi" + b"\x00" * 64


@pytest.fixture()
def keys():
    private, public = new_signing_key()
    return private, public


def manifest_payload(version="0.2.0", **overrides):
    body = {
        "version": version,
        "versionCode": 20,
        "publishedAt": "2026-11-08T10:00:00+08:00",
        "digestSha256": hashlib.sha256(PAYLOAD).hexdigest(),
        "url": "https://releases.researchforge.example/desktop-0.2.0.msi",
        "notes": "Pilot build",
        "channel": "stable",
        "minSupportedVersion": "0.1.0",
    }
    body.update(overrides)
    return body


def test_a_signed_manifest_from_a_newer_version_is_accepted(keys):
    private, public = keys
    manifest = parse_manifest(manifest_payload())
    signature = sign_manifest(manifest, private)
    verdict = verify_update(manifest, signature, public_key=public, current_version="0.1.0", payload=PAYLOAD)
    assert verdict["ok"] is True
    assert verdict["toVersion"] == "0.2.0"
    assert verdict["bytes"] == len(PAYLOAD)


def test_a_tampered_manifest_is_refused(keys):
    private, public = keys
    manifest = parse_manifest(manifest_payload())
    signature = sign_manifest(manifest, private)
    rewritten = parse_manifest(manifest_payload(version="0.3.0"))
    with pytest.raises(UpdateError, match="signature does not verify"):
        verify_update(rewritten, signature, public_key=public, current_version="0.1.0")


def test_a_signature_from_another_key_is_refused(keys):
    _private, public = keys
    other_private, _other_public = new_signing_key()
    manifest = parse_manifest(manifest_payload())
    signature = sign_manifest(manifest, other_private)
    with pytest.raises(UpdateError, match="signature does not verify"):
        verify_update(manifest, signature, public_key=public, current_version="0.1.0")


def test_a_downloaded_package_that_does_not_match_the_digest_is_refused(keys):
    private, public = keys
    manifest = parse_manifest(manifest_payload())
    signature = sign_manifest(manifest, private)
    with pytest.raises(UpdateError, match="does not match the signed digest"):
        verify_update(manifest, signature, public_key=public, current_version="0.1.0", payload=b"evil" + PAYLOAD)


def test_downgrades_and_same_versions_are_refused(keys):
    private, public = keys
    manifest = parse_manifest(manifest_payload())
    signature = sign_manifest(manifest, private)
    for current in ("0.2.0", "0.3.0"):
        with pytest.raises(UpdateError, match="not newer"):
            verify_update(manifest, signature, public_key=public, current_version=current)


def test_a_release_that_needs_a_newer_base_is_refused(keys):
    private, public = keys
    manifest = parse_manifest(manifest_payload(minSupportedVersion="0.5.0"))
    signature = sign_manifest(manifest, private)
    with pytest.raises(UpdateError, match="needs at least 0.5.0"):
        verify_update(manifest, signature, public_key=public, current_version="0.1.0")


def test_a_manifest_for_a_future_updater_schema_is_refused(keys):
    private, public = keys
    manifest = parse_manifest(manifest_payload(manifestVersion=9))
    signature = sign_manifest(manifest, private)
    with pytest.raises(UpdateError, match="needs updater v9"):
        verify_update(manifest, signature, public_key=public, current_version="0.1.0")


def test_manifest_validation_rejects_the_obvious_mistakes():
    with pytest.raises(UpdateError, match="missing"):
        parse_manifest({"version": "1.0.0"})
    with pytest.raises(UpdateError, match="unknown channel"):
        parse_manifest(manifest_payload(channel="nightly"))
    with pytest.raises(UpdateError, match="digestSha256"):
        parse_manifest(manifest_payload(digestSha256="not-a-digest"))
    with pytest.raises(UpdateError, match="https"):
        parse_manifest(manifest_payload(url="http://releases.example/desktop.msi"))
    with pytest.raises(UpdateError, match="major.minor.patch"):
        parse_manifest(manifest_payload(version="2.0"))


def test_the_manifest_round_trips_through_json(keys):
    private, public = keys
    manifest = parse_manifest(manifest_payload())
    again = parse_manifest(json.loads(manifest_to_json(manifest)))
    assert again.describe() == manifest.describe()
    signature = sign_manifest(again, private)
    assert verify_update(again, signature, public_key=public, current_version="0.1.0")["ok"] is True


def test_version_comparison_orders_numerically():
    assert compare_versions("0.10.0", "0.9.0") > 0
    assert compare_versions("1.0.0", "1.0.0") == 0
    assert compare_versions("0.1.1", "0.1.2") < 0


def test_a_public_key_derived_from_the_private_key_matches(keys):
    private, public = keys
    assert public_key_for(private) == public

# --- key rotation (task E) -------------------------------------------------------------


def test_a_rotation_window_accepts_a_signature_from_either_key(keys):
    """During a rotation a build ships both keys; either one may have signed the release."""

    old_private, old_public = keys
    new_private, new_public = new_signing_key()
    manifest = parse_manifest(manifest_payload())

    old_signature = sign_manifest(manifest, old_private)
    new_signature = sign_manifest(manifest, new_private)

    first = verify_update(
        manifest, old_signature, public_keys=(old_public, new_public), current_version="0.1.0", payload=PAYLOAD
    )
    second = verify_update(
        manifest, new_signature, public_keys=(old_public, new_public), current_version="0.1.0", payload=PAYLOAD
    )
    assert first["ok"] and second["ok"]
    assert first["keyCount"] == 2 and second["keyCount"] == 2
    assert len(first["signingKeyFingerprint"]) == 16
    assert first["signingKeyFingerprint"] != second["signingKeyFingerprint"]


def test_a_retired_key_is_refused_once_it_leaves_the_build(keys):
    old_private, old_public = keys
    new_private, new_public = new_signing_key()
    manifest = parse_manifest(manifest_payload())
    old_signature = sign_manifest(manifest, old_private)

    with pytest.raises(UpdateError):
        verify_update(manifest, old_signature, public_keys=(new_public,), current_version="0.1.0", payload=PAYLOAD)

    # and the new key still works, so the rotation did not brick anything
    assert verify_update(
        manifest, sign_manifest(manifest, new_private), public_keys=(new_public,), current_version="0.1.0", payload=PAYLOAD
    )["ok"]


def test_verifying_without_any_key_is_an_error():
    with pytest.raises(UpdateError):
        verify_update(parse_manifest(manifest_payload()), "sig", current_version="0.1.0", payload=PAYLOAD)


def test_the_key_tool_refuses_to_write_inside_the_repository(scratch):
    """A real signing key must never be created in the working tree."""

    import subprocess
    import sys

    repo = pathlib.Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, str(repo / "scripts" / "p7_signing_key.py"), "generate", "--out", str(repo / "docs" / "keys")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(repo),
    )
    assert result.returncode != 0
    assert "must not live inside the repository" in result.stdout + result.stderr
    assert not (repo / "docs" / "keys").exists()
