"""Task E: operate the release signing key without ever putting it in the repository.

The tool is deliberately small, and deliberately refuses the dangerous things:

* ``generate`` refuses to write a private key inside the git working tree;
* nothing ever prints, logs or writes the private key bytes except the one file you named;
* ``sign`` refuses to read a private key that other users can read on POSIX;
* the private key file is created with owner-only permissions where the OS supports it.

Usage::

    python scripts/p7_signing_key.py generate --out D:\\keys\\researchforge-2026
    python scripts/p7_signing_key.py fingerprint --public D:\\keys\\researchforge-2026\\researchforge-signing.pub
    python scripts/p7_signing_key.py sign --key D:\\keys\\...\\researchforge-signing.key --manifest update.json --out update.sig
    python scripts/p7_signing_key.py verify --public D:\\keys\\...\\researchforge-signing.pub --manifest update.json --signature update.sig
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import stat
import sys
from datetime import datetime, timezone
from typing import Any

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from runtime.security.installer_signing import (  # noqa: E402
    SigningError,
    canonical_manifest,
    new_signing_key,
    public_key_for,
    sign_payload,
    signature_matches,
)

PRIVATE_NAME = "researchforge-signing.key"
PUBLIC_NAME = "researchforge-signing.pub"
KEYRING_NAME = "KEYRING.json"


class KeyToolError(RuntimeError):
    pass


def fingerprint(public_key: str) -> str:
    import base64

    return hashlib.sha256(base64.b64decode(public_key)).hexdigest()


def _inside_repo(path: pathlib.Path) -> bool:
    try:
        path.resolve().relative_to(REPO.resolve())
    except ValueError:
        return False
    return True


def _gitignored(path: pathlib.Path) -> bool:
    """True when git would never track files here (used to allow a throwaway test key)."""

    import subprocess

    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        result = subprocess.run(
            ["git", "check-ignore", "-q", str(probe)],
            cwd=str(REPO),
            capture_output=True,
        )
    except OSError:
        return False
    return result.returncode == 0


def _assert_outside_repo(path: pathlib.Path, *, what: str, ephemeral: bool = False) -> None:
    if not _inside_repo(path):
        return
    if ephemeral and _gitignored(path):
        return
    raise KeyToolError(
        f"{what} must not live inside the repository ({REPO}); choose a directory outside the working "
        "tree, or pass --ephemeral to use a git-ignored scratch directory for a throwaway key"
    )


def _restrict(path: pathlib.Path) -> None:
    """Best-effort owner-only permissions; Windows ACLs need icacls and are documented instead."""

    try:
        mode = path.stat().st_mode
        path.chmod(mode & ~(stat.S_IRWXG | stat.S_IRWXO))
    except OSError:
        pass


def generate(out: pathlib.Path, *, ephemeral: bool = False) -> dict[str, Any]:
    _assert_outside_repo(out, what="the signing key directory", ephemeral=ephemeral)
    out.mkdir(parents=True, exist_ok=True)
    private_path = out / PRIVATE_NAME
    public_path = out / PUBLIC_NAME
    if private_path.exists() or public_path.exists():
        raise KeyToolError(
            f"{out} already holds a key pair; refusing to overwrite it - move it aside or pick another directory"
        )

    private_b64, public_b64 = new_signing_key()
    if public_key_for(private_b64) != public_b64:
        raise KeyToolError("the generated key pair does not round-trip")

    private_path.write_text(private_b64 + "\n", encoding="ascii")
    _restrict(private_path)
    public_path.write_text(public_b64 + "\n", encoding="ascii")

    record = {
        "format": "researchforge-signing-keyring/1",
        "createdAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "publicKey": public_b64,
        "fingerprint": fingerprint(public_b64),
        "privateKeyFile": PRIVATE_NAME,
        "note": "The private key is NOT backed up by this tool. Copy it to offline media now.",
    }
    (out / KEYRING_NAME).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return {
        "ok": True,
        "directory": str(out),
        "publicKey": public_b64,
        "fingerprint": record["fingerprint"],
        "privateKeyPath": str(private_path),
        "ephemeral": ephemeral,
        "permissionNote": "owner-only mode requested; on Windows set an ACL with icacls (see the runbook)",
        "nextSteps": [
            "copy the private key to offline media (two copies, separate locations)",
            "record the fingerprint in the release checklist",
            "never commit this directory",
        ],
    }


def _read_private(path: pathlib.Path) -> str:
    if not path.is_file():
        raise KeyToolError(f"no private key at {path}")
    if os.name == "posix":
        mode = path.stat().st_mode
        if mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise KeyToolError(f"{path} is readable by other users; chmod 600 it before signing")
    return path.read_text(encoding="ascii").strip()


def sign(*, key_path: pathlib.Path, manifest_path: pathlib.Path, out: pathlib.Path) -> dict[str, Any]:
    private_b64 = _read_private(key_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    signature = sign_payload(private_b64, canonical_manifest(manifest))
    out.write_text(signature + "\n", encoding="ascii")
    return {
        "ok": True,
        "signature": signature,
        "signaturePath": str(out),
        "publicKey": public_key_for(private_b64),
        "fingerprint": fingerprint(public_key_for(private_b64)),
        "manifest": str(manifest_path),
    }


def verify(*, public_path: pathlib.Path, manifest_path: pathlib.Path, signature_path: pathlib.Path) -> dict[str, Any]:
    public_b64 = public_path.read_text(encoding="ascii").strip()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    signature = signature_path.read_text(encoding="ascii").strip()
    ok = signature_matches(public_b64, canonical_manifest(manifest), signature)
    return {
        "ok": ok,
        "code": "verified" if ok else "signature-mismatch",
        "fingerprint": fingerprint(public_b64),
        "manifest": str(manifest_path),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ResearchForge release signing key helper")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="create a new Ed25519 key pair outside the repository")
    gen.add_argument("--out", required=True, type=pathlib.Path)
    gen.add_argument(
        "--ephemeral",
        action="store_true",
        help="allow a git-ignored directory inside the repository for a throwaway test key",
    )

    sig = sub.add_parser("sign", help="sign a canonical update manifest")
    sig.add_argument("--key", required=True, type=pathlib.Path)
    sig.add_argument("--manifest", required=True, type=pathlib.Path)
    sig.add_argument("--out", required=True, type=pathlib.Path)

    ver = sub.add_parser("verify", help="verify a signature against a manifest")
    ver.add_argument("--public", required=True, type=pathlib.Path)
    ver.add_argument("--manifest", required=True, type=pathlib.Path)
    ver.add_argument("--signature", required=True, type=pathlib.Path)

    fp = sub.add_parser("fingerprint", help="print the fingerprint of a public key")
    fp.add_argument("--public", required=True, type=pathlib.Path)

    args = parser.parse_args(argv)
    try:
        if args.command == "generate":
            result = generate(args.out, ephemeral=args.ephemeral)
        elif args.command == "sign":
            result = sign(key_path=args.key, manifest_path=args.manifest, out=args.out)
        elif args.command == "verify":
            result = verify(public_path=args.public, manifest_path=args.manifest, signature_path=args.signature)
        else:
            public_b64 = args.public.read_text(encoding="ascii").strip()
            result = {"ok": True, "fingerprint": fingerprint(public_b64)}
    except (KeyToolError, SigningError, OSError, ValueError) as error:
        print(json.dumps({"ok": False, "error": f"{type(error).__name__}: {error}"}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
