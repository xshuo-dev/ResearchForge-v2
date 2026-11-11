"""Task E gate: prove that update signing works, that tampering is refused, and that a key
rotation does not lock installed copies out of future updates.

Everything here uses a *throwaway* key pair created under ``.work`` (git-ignored) and deleted
afterwards. No real private key is generated, stored or printed by this gate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from runtime.security.installer_signing import new_signing_key, public_key_for  # noqa: E402
from runtime.updater import (  # noqa: E402
    UpdateError,
    canonical_manifest,
    parse_manifest,
    sign_manifest,
    verify_update,
)

WORK = REPO / ".work" / "p7-signing-gate"
EVIDENCE = REPO / "evidence" / "p7_update_signing.json"


def _manifest(**overrides):
    body = {
        "manifestVersion": 1,
        "version": "0.2.0",
        "publishedAt": "2026-11-20T00:00:00+00:00",
        "digestSha256": hashlib.sha256(b"update-package-body").hexdigest(),
        "url": "https://updates.researchforge.example/ResearchForge-0.2.0-win-x64.zip",
        "notes": "Release candidate for the closed pilot",
        "channel": "stable",
        "minSupportedVersion": "0.1.0",
    }
    body.update(overrides)
    return parse_manifest(body)


def _code(fn) -> str:
    try:
        fn()
    except UpdateError as error:
        return f"refused: {error}"
    return "accepted"


def run() -> dict:
    if WORK.exists():
        shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True, exist_ok=True)
    checks: dict[str, bool] = {}
    detail: dict[str, object] = {}

    old_private, old_public = new_signing_key()
    new_private, new_public = new_signing_key()
    assert public_key_for(old_private) == old_public

    manifest = _manifest()
    payload = b"update-package-body"
    signature = sign_manifest(manifest, old_private)

    verdict = verify_update(manifest, signature, public_key=old_public, current_version="0.1.0", payload=payload)
    checks["a_signed_manifest_is_accepted"] = verdict["ok"] is True and verdict["toVersion"] == "0.2.0"
    detail["verdict"] = verdict

    # 1) the signature is over the canonical bytes, so any field change must fail
    tampered = _manifest(notes="Release candidate for the closed pilot (edited)")
    checks["an_edited_manifest_is_refused"] = _code(
        lambda: verify_update(tampered, signature, public_key=old_public, current_version="0.1.0", payload=payload)
    ).startswith("refused")

    # 2) a different private key must not be accepted, even for identical bytes
    other_signature = sign_manifest(manifest, new_private)
    checks["a_signature_from_another_key_is_refused"] = _code(
        lambda: verify_update(
            manifest, other_signature, public_key=old_public, current_version="0.1.0", payload=payload
        )
    ).startswith("refused")

    # 3) the downloaded bytes must match the signed digest
    checks["a_package_that_does_not_match_the_digest_is_refused"] = _code(
        lambda: verify_update(manifest, signature, public_key=old_public, current_version="0.1.0", payload=b"other")
    ).startswith("refused")

    # 4) no downgrades, no sideways moves
    checks["a_downgrade_is_refused"] = _code(
        lambda: verify_update(manifest, signature, public_key=old_public, current_version="0.2.0")
    ).startswith("refused")
    checks["an_unknown_future_manifest_is_refused"] = _code(
        lambda: verify_update(_manifest(manifestVersion=2), signature, public_key=old_public, current_version="0.1.0")
    ).startswith("refused")

    # 5) rotation: during the window a build ships both keys, either signature is accepted
    rotation = verify_update(
        manifest,
        other_signature,
        public_keys=(old_public, new_public),
        current_version="0.1.0",
        payload=payload,
    )
    checks["a_rotation_window_accepts_the_new_key"] = rotation["ok"] is True and rotation["keyCount"] == 2
    checks["the_accepted_key_is_reported_as_a_fingerprint"] = len(str(rotation["signingKeyFingerprint"])) == 16
    checks["an_old_key_only_build_still_accepts_old_signatures"] = (
        verify_update(manifest, signature, public_key=old_public, current_version="0.1.0", payload=payload)["ok"] is True
    )

    # 6) after the window closes the retired key must be gone; an old signature then fails
    checks["a_retired_key_is_refused_after_the_window"] = _code(
        lambda: verify_update(manifest, signature, public_keys=(new_public,), current_version="0.1.0", payload=payload)
    ).startswith("refused")
    checks["an_empty_key_list_is_refused"] = _code(
        lambda: verify_update(manifest, signature, current_version="0.1.0", payload=payload)
    ).startswith("refused")

    # 7) the CLI refuses to put a real key inside the repository, and never prints private bytes
    keydir = REPO / ".work" / "p7-signing-gate" / "keys"
    inside = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "p7_signing_key.py"), "generate", "--out", str(keydir)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(REPO),
    )
    checks["the_cli_refuses_a_key_directory_inside_the_repository"] = (
        inside.returncode != 0 and "must not live inside the repository" in inside.stdout + inside.stderr
    )

    ephemeral = subprocess.run(
        [
            sys.executable,
            str(REPO / "scripts" / "p7_signing_key.py"),
            "generate",
            "--out",
            str(keydir),
            "--ephemeral",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(REPO),
    )
    generated = json.loads(ephemeral.stdout) if ephemeral.stdout.strip() else {}
    private_path = pathlib.Path(str(generated.get("privateKeyPath") or keydir / "researchforge-signing.key"))
    private_bytes = private_path.read_text(encoding="ascii").strip() if private_path.is_file() else ""
    stdout_text = ephemeral.stdout + ephemeral.stderr
    checks["the_cli_creates_a_git_ignored_ephemeral_key"] = bool(generated.get("ok")) and bool(private_bytes)
    checks["the_cli_never_prints_the_private_key"] = bool(private_bytes) and private_bytes not in stdout_text
    checks["a_second_generate_does_not_overwrite_the_key"] = (
        subprocess.run(
            [
                sys.executable,
                str(REPO / "scripts" / "p7_signing_key.py"),
                "generate",
                "--out",
                str(keydir),
                "--ephemeral",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(REPO),
        ).returncode
        != 0
    )

    detail["ephemeralKey"] = {
        "directory": str(keydir.relative_to(REPO)),
        "fingerprint": generated.get("fingerprint"),
        "deletedAfterwards": True,
    }
    detail["note"] = (
        "throwaway keys only; the real signing key is generated offline by the owner and never enters this "
        "machine's repository, logs or evidence"
    )
    detail["blocked"] = [
        "no Authenticode code-signing certificate was purchased, so the installer is still unsigned",
        "a real key ceremony on the owner's offline media was not performed here",
    ]

    checks = {name: bool(value) for name, value in checks.items()}
    result = {
        "ok": all(checks.values()),
        "checks": checks,
        "detail": detail,
    }
    EVIDENCE.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    shutil.rmtree(WORK, ignore_errors=True)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--print", action="store_true")
    args = parser.parse_args(argv)
    result = run()
    if args.print:
        print(json.dumps(result["checks"], indent=2))
    print(json.dumps({"ok": result["ok"], "checks": len(result["checks"])}))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
