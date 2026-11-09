"""P7-01: build an SBOM of everything this product actually ships with.

Sources, all local and real:

* the Python runtime in ``.venv`` (``importlib.metadata``: name, version, licence,
  licence text file, home page, install location);
* the Cargo dependency tree from ``apps/desktop/src-tauri/Cargo.lock``;
* the bundled web bundle's declared npm dependencies from ``package.json``.

The output is CycloneDX 1.5 shaped plus a ``redistribution`` section that answers the
only question that matters for a commercial release: which components forbid or
constrain shipping them inside a proprietary product.

Usage:  .venv\\Scripts\\python.exe scripts\\p7_sbom.py
"""

from __future__ import annotations

import hashlib
import importlib.metadata as md
import json
import os
import pathlib
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence" / "p7_sbom.json"
TAURI_DIR = ROOT / "apps" / "desktop" / "src-tauri"
PKG_JSON = ROOT / "package.json"
NODE_MODULES = ROOT / "node_modules"

#: `License :: OSI Approved :: MIT License` -> MIT. Declared metadata, not a guess.
CLASSIFIER_LICENCES = {
    "mit": "MIT",
    "apache": "Apache-2.0",
    "bsd": "BSD-3-Clause",
    "isc": "ISC",
    "mpl": "MPL-2.0",
    "psf": "PSF-2.0",
    "unlicense": "Unlicense",
    "lgpl": "LGPL",
    "gpl": "GPL",
}

#: Constraints that matter when the product is distributed as a closed-source binary.
CONSTRAINTS = [
    (re.compile(r"\bAGPL|GNU Affero", re.I), "network-copyleft", "AGPL 3.0: network use triggers source disclosure"),
    (re.compile(r"\bGPL-?3|\bGPLv3|\bGNU General Public License v3", re.I), "strong-copyleft", "GPL 3.0: cannot ship inside a proprietary binary"),
    (re.compile(r"\bGPL-?2|\bGPLv2|\bGNU General Public License v2", re.I), "strong-copyleft", "GPL 2.0: cannot ship inside a proprietary binary"),
    (re.compile(r"\bLGPL|\bLesser General Public", re.I), "weak-copyleft", "LGPL: dynamic linking is acceptable, static linking carries obligations"),
    (re.compile(r"\bMPL|\bMozilla Public", re.I), "file-copyleft", "MPL 2.0: modified files must be published"),
    (re.compile(r"\bEUPL", re.I), "weak-copyleft", "EUPL: copyleft with compatibility clauses"),
    (re.compile(r"proprietary|all rights reserved|commercial license", re.I), "proprietary", "proprietary terms: redistribution needs a written licence"),
    (re.compile(r"unknown|^$", re.I), "unknown", "no licence metadata: must be resolved before shipping"),
]

#: Carried over from the P0-A audit: these wheels declare nothing usable.
UPSTREAM_OVERRIDES = {
    "openhands-sdk": "MIT",
    "openhands-tools": "MIT",
    "agent-client-protocol": "Apache-2.0",
}


def _licence_text_files(dist: md.Distribution) -> list[str]:
    """Which licence files the installed distribution actually carries."""

    names = []
    for entry in dist.files or []:
        name = entry.name.upper()
        if name.startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE")):
            names.append(str(entry).replace("\\", "/"))
    return sorted(set(names))[:6]


CURATED = pathlib.Path(__file__).resolve().parents[1] / "third_party" / "licences"


def _curated_files(name: str) -> list[str]:
    """Licence texts kept beside the payload for components whose wheel ships none."""

    folder = CURATED / name
    if not folder.is_dir():
        return []
    return sorted(
        str(path.relative_to(CURATED)).replace("\\", "/")
        for path in folder.iterdir()
        if path.is_file() and path.name != "PROVENANCE.json"
    )[:6]


def _curated_method(name: str) -> str:
    record = CURATED / name / "PROVENANCE.json"
    if not record.is_file():
        return ""
    try:
        return json.loads(record.read_text(encoding="utf-8")).get("method") or ""
    except Exception:  # noqa: BLE001 - provenance is advisory, never fatal
        return ""


def _licence_from_classifier(classifiers: list[str]) -> str:
    for classifier in classifiers:
        tail = classifier.rsplit("::", 1)[-1].strip().lower()
        for needle, spdx in CLASSIFIER_LICENCES.items():
            if needle in tail:
                return spdx
        if "public domain" in tail:
            return "Unlicense"
    return ""


def _classify(licence: str) -> tuple[str, str]:
    for pattern, kind, note in CONSTRAINTS:
        if pattern.search(licence or ""):
            return kind, note
    return "permissive", "no redistribution constraint detected"


def python_components() -> list[dict]:
    components = []
    for dist in sorted(md.distributions(), key=lambda d: (d.metadata["Name"] or "").lower()):
        name = dist.metadata["Name"] or ""
        if not name:
            continue
        version = dist.version or ""
        meta = dist.metadata
        licence = (meta.get("License-Expression") or meta.get("License") or "").strip()
        if licence and len(licence) > 200:  # some packages dump the full text here
            licence = licence.splitlines()[0][:200]
        classifiers = [c for c in (meta.get_all("Classifier") or []) if c.startswith("License ::")]
        if not licence or licence.upper() == "UNKNOWN":
            licence = UPSTREAM_OVERRIDES.get(name.lower(), "") or _licence_from_classifier(classifiers)
        kind, note = _classify(licence or "unknown")
        files = _licence_text_files(dist)
        curated = _curated_files(name)
        components.append(
            {
                "type": "library",
                "ecosystem": "pypi",
                "name": name,
                "version": version,
                "licence": licence or "unknown",
                "licenceClassifiers": classifiers,
                "licenceTextFiles": files,
                "curatedTextFiles": curated,
                "licenceTextSource": "distribution" if files else ("curated" if curated else "none"),
                "licenceTextMethod": "" if files else _curated_method(name),
                "hasLicenceText": bool(files or curated),
                "homePage": meta.get("Home-page") or "",
                "constraint": kind,
                "constraintNote": note,
            }
        )
    return components


def cargo_components() -> list[dict]:
    """Ask cargo itself: `Cargo.lock` records versions but not licences.

    ``cargo metadata --offline`` reads the already-downloaded registry index, so this
    needs no network and reports what the compiled binary is actually built from.
    """

    tools = ROOT / ".tools"
    executable = next(
        (candidate for candidate in (tools / "cargo" / "bin" / "cargo.exe", tools / "cargo" / "bin" / "cargo") if candidate.exists()),
        None,
    )
    if executable is None:
        print("cargo executable is not present in .tools", file=sys.stderr)
        return []
    env = dict(os.environ)
    for name, sub in (("CARGO_HOME", "cargo"), ("RUSTUP_HOME", "rustup")):
        candidate = tools / sub
        if candidate.exists():
            env[name] = str(candidate)
    temp = tools / "tmp"
    if temp.exists():
        env["TEMP"] = env["TMP"] = str(temp)
    # Windows environment blocks are case-insensitive but a dict is not: "Path" already
    # exists, so writing "PATH" would create a second entry the child may ignore.
    for key in list(env):
        if key.upper() == "PATH":
            env.pop(key)
    env["PATH"] = str(tools / "cargo" / "bin") + os.pathsep + os.environ.get("PATH", "")
    try:
        completed = subprocess.run(
            [str(executable), "metadata", "--offline", "--format-version", "1"],
            cwd=TAURI_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=300,
        )
    except (OSError, subprocess.SubprocessError) as error:  # pragma: no cover - environment specific
        print(f"cargo metadata unavailable: {error}", file=sys.stderr)
        return []
    if completed.returncode != 0:  # pragma: no cover - environment specific
        print(f"cargo metadata failed: {completed.stderr.strip()[:200]}", file=sys.stderr)
        return []
    packages = json.loads(completed.stdout).get("packages") or []
    components = []
    for package in packages:
        licence = (package.get("license") or "").strip()
        kind, note = _classify(licence or "unknown")
        components.append(
            {
                "type": "library",
                "ecosystem": "cargo",
                "name": package.get("name", ""),
                "version": package.get("version", ""),
                "licence": licence or "unknown",
                "licenceTextFiles": [package["license_file"]] if package.get("license_file") else [],
                "hasLicenceText": bool(package.get("license_file")),
                "homePage": package.get("repository") or "",
                "constraint": kind,
                "constraintNote": note,
            }
        )
    return components


def npm_components() -> list[dict]:
    """Read the licence each installed package declares in its own ``package.json``."""

    if not PKG_JSON.exists():
        return []
    declared = json.loads(PKG_JSON.read_text(encoding="utf-8"))
    components = []
    for section in ("dependencies", "devDependencies"):
        for name, version in (declared.get(section) or {}).items():
            manifest = NODE_MODULES / name / "package.json"
            licence = ""
            home = ""
            resolved = str(version).lstrip("^~")
            if manifest.exists():
                try:
                    local = json.loads(manifest.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    local = {}
                raw = local.get("license")
                licence = raw if isinstance(raw, str) else ""
                home = local.get("homepage") or ""
                resolved = local.get("version") or resolved
            kind, note = _classify(licence or "unknown")
            components.append(
                {
                    "type": "library",
                    "ecosystem": "npm",
                    "name": name,
                    "version": resolved,
                    "licence": licence or "unknown",
                    "licenceTextFiles": [],
                    "hasLicenceText": False,
                    "homePage": home,
                    "constraint": kind,
                    "constraintNote": note if licence else "package is not installed locally",
                }
            )
    return components


def main() -> int:
    python = python_components()
    cargo = cargo_components()
    npm = npm_components()
    everything = python + cargo + npm

    by_kind: dict[str, list[str]] = {}
    for component in everything:
        by_kind.setdefault(component["constraint"], []).append(f"{component['name']}@{component['version']}")

    blocking = sorted(
        set(by_kind.get("proprietary", [])) | set(by_kind.get("strong-copyleft", [])) | set(by_kind.get("network-copyleft", []))
    )
    unknown = sorted(by_kind.get("unknown", []))
    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": "urn:uuid:"
        + hashlib.sha256(
            json.dumps([c["name"] + c["version"] for c in everything], sort_keys=True).encode()
        ).hexdigest()[:32],
        "components": everything,
        "counts": {
            "total": len(everything),
            "pypi": len(python),
            "cargo": len(cargo),
            "npm": len(npm),
            "byConstraint": {kind: len(items) for kind, items in sorted(by_kind.items())},
        },
        "redistribution": {
            "blocking": blocking,
            "unknown": unknown,
            "missingLicenceText": sorted(
                f"{c['name']}@{c['version']}" for c in python if not c["hasLicenceText"]
            ),
            "curatedLicenceText": {
                c["name"]: c["licenceTextMethod"] for c in python if c["licenceTextSource"] == "curated"
            },
            "note": (
                "blocking lists components whose terms forbid shipping them inside a proprietary "
                "binary; unknown lists components whose licence could not be resolved and must be "
                "settled before a release build is published. curatedLicenceText names the "
                "method used for each component whose own distribution ships no licence file."
            ),
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        json.dumps(
            {
                "ok": True,
                "out": str(OUT.relative_to(ROOT)),
                "counts": payload["counts"],
                "blocking": len(blocking),
                "unknown": len(unknown),
                "missingLicenceText": len(payload["redistribution"]["missingLicenceText"]),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
