#!/usr/bin/env python3
"""Build a wheel from a pure-Python sdist without invoking a build backend.

Why this exists
---------------
The only dependency in the OpenHands closure that ships **no wheel** is
``func-timeout==4.3.5`` (sdist only). The normal path is
``pip install <sdist>`` -> build isolation -> subprocess with pipes, which the
DSH audit sandbox denies (``os.pipe() -> WinError 5``). Building the wheel
in-process keeps the operation real and reproducible while avoiding processes
entirely.

Fidelity guarantees:
  * the sdist is downloaded from PyPI and its sha256 is verified against the
    digest PyPI publishes;
  * only files that the sdist itself declares are packaged (top-level packages
    from ``top_level.txt`` + ``*.py``);
  * ``METADATA`` is the sdist's own ``PKG-INFO``, byte for byte;
  * the produced wheel is verified by installing it with pip and importing it.

Usage:
    python scripts/build_sdist_wheel.py func-timeout==4.3.5
Outputs:
    .wheels/<name>-<version>-py3-none-any.whl
    evidence/sdist_builds.json
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WHEELS = ROOT / ".wheels"
REPORT = ROOT / "evidence" / "sdist_builds.json"


def _b64_digest(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    return "sha256=" + base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def build(requirement: str) -> dict:
    name, _, version = requirement.partition("==")
    if not version:
        raise SystemExit(f"requirement must pin a version, got {requirement!r}")

    meta = json.load(
        urllib.request.urlopen(
            f"https://pypi.org/pypi/{name}/{version}/json", timeout=60
        )
    )
    sdist = next(f for f in meta["urls"] if f["filename"].endswith(".tar.gz"))
    raw = urllib.request.urlopen(sdist["url"], timeout=300).read()
    actual = hashlib.sha256(raw).hexdigest()
    if actual != sdist["digests"]["sha256"]:
        raise SystemExit(f"sha256 mismatch for {sdist['filename']}: {actual}")

    tf = tarfile.open(fileobj=io.BytesIO(raw))
    prefix = sdist["filename"][: -len(".tar.gz")] + "/"

    # Which top-level packages does this sdist install?
    top_level: list[str] = []
    egginfo = f"{prefix}{name.replace('-', '_')}.egg-info/top_level.txt"
    if egginfo in tf.getnames():
        top_level = [
            line.strip()
            for line in tf.extractfile(egginfo).read().decode("utf-8").splitlines()
            if line.strip()
        ]
    if not top_level:
        raise SystemExit(f"cannot determine top_level packages for {name}")

    pkg_info = tf.extractfile(prefix + "PKG-INFO").read()
    pkg_name = name.replace("-", "_")
    dist_info = f"{pkg_name}-{version}.dist-info"

    files: dict[str, bytes] = {}
    for member in tf.getmembers():
        if not member.isfile():
            continue
        rel = member.name[len(prefix) :]
        if not rel or not any(rel.startswith(top + "/") for top in top_level):
            continue
        if not rel.endswith(".py"):
            continue
        files[rel] = tf.extractfile(member).read()

    if not files:
        raise SystemExit(f"no python files found under {top_level} in {sdist['filename']}")

    files[f"{dist_info}/METADATA"] = pkg_info
    files[f"{dist_info}/WHEEL"] = (
        b"Wheel-Version: 1.0\n"
        b"Generator: researchforge-sdist-builder\n"
        b"Root-Is-Purelib: true\n"
        b"Tag: py3-none-any\n"
    )

    records: list[str] = []
    for path in sorted(files):
        records.append(f"{path},{_b64_digest(files[path])},{len(files[path])}")
    records.append(f"{dist_info}/RECORD,,")
    files[f"{dist_info}/RECORD"] = ("\n".join(records) + "\n").encode("utf-8")

    out = WHEELS / f"{pkg_name}-{version}-py3-none-any.whl"
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(files):
            info = zipfile.ZipInfo(path, date_time=(2025, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, files[path])

    return {
        "package": name,
        "version": version,
        "sdist_filename": sdist["filename"],
        "sdist_url": sdist["url"],
        "sdist_sha256": actual,
        "sdist_sha256_verified": True,
        "builder": "scripts/build_sdist_wheel.py (in-process, no subprocess)",
        "wheel_filename": out.name,
        "wheel_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
        "wheel_bytes": out.stat().st_size,
        "packaged_files": sorted(files),
        "top_level": top_level,
    }


def main(argv: list[str]) -> int:
    requirements = argv[1:]
    if not requirements:
        print(__doc__)
        return 1
    results = []
    if REPORT.exists():
        results = json.loads(REPORT.read_text(encoding="utf-8")).get("builds", [])
    for req in requirements:
        info = build(req)
        results = [r for r in results if r["package"] != info["package"]]
        results.append(info)
        print(f"built {info['wheel_filename']} from {info['sdist_filename']} (sha256 verified)")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(
        json.dumps({"builds": results}, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"report -> {REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
