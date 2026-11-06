"""Summarise the licences of the pinned dependency closure (P0-A artefact).

Reads ``evidence/wheels_manifest.json`` (produced by ``scripts/fetch_wheels.py``)
and writes ``evidence/p0a_licenses.json`` with a per-licence breakdown, the list
of packages whose licence metadata is missing, and the copyleft flags that
matter for shipping a commercial desktop product.

Usage:  .venv\\Scripts\\python.exe scripts\\license_audit.py
"""

from __future__ import annotations

import collections
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "evidence" / "wheels_manifest.json"
OUT = ROOT / "evidence" / "p0a_licenses.json"

# Licence families that constrain redistribution of a closed-source desktop app.
COPYLEFT = [
    (re.compile(r"\bLGPL", re.I), "weak-copyleft", "LGPL: dynamic linking is OK, static linking / modification has obligations"),
    (re.compile(r"\bGPL", re.I), "strong-copyleft", "GPL: cannot ship inside a proprietary binary"),
    (re.compile(r"\bAGPL", re.I), "network-copyleft", "AGPL: SaaS/network use triggers source disclosure"),
    (re.compile(r"\bMPL", re.I), "file-copyleft", "MPL: modified files must be published"),
    (re.compile(r"\bEUPL", re.I), "weak-copyleft", "EUPL: copyleft with compatibility clauses"),
]

# Some wheels ship no licence file and no classifier at all. For those the
# licence is resolved from the upstream repository the wheel's Metadata
# Project-URL points at (recorded with the query that proved it).
UPSTREAM_OVERRIDES = {
    "openhands-sdk": {
        "licence": "MIT",
        "source": "https://api.github.com/repos/OpenHands/software-agent-sdk",
        "field": "license.spdx_id",
        "metadata_homepage": "https://github.com/OpenHands/software-agent-sdk",
    },
    "openhands-tools": {
        "licence": "MIT",
        "source": "https://api.github.com/repos/OpenHands/software-agent-sdk",
        "field": "license.spdx_id",
        "metadata_homepage": "https://github.com/OpenHands/software-agent-sdk",
    },
    "agent-client-protocol": {
        "licence": "Apache-2.0",
        "source": "https://api.github.com/repos/agentclientprotocol/python-sdk",
        "field": "license.spdx_id",
        "metadata_homepage": "https://github.com/agentclientprotocol/python-sdk",
    },
}

# Non-licence classifiers occasionally land in the licence-ish fields.
IGNORED_CLASSIFIER_PREFIXES = ("License :: OSI Approved ::",)


def _classifier_licence(pkg: dict) -> str | None:
    for value in pkg.get("classifiers_license") or []:
        if value.startswith(IGNORED_CLASSIFIER_PREFIXES):
            return value.split("::")[-1].strip()
    return None


def _first_line(value: str, limit: int = 80) -> str:
    for line in value.splitlines():
        line = line.strip()
        if line:
            return line[:limit]
    return value.strip()[:limit]


def licence_of(pkg: dict) -> str | None:
    # Multi-line full licence texts (matplotlib, numpy, ...) live in ``license``;
    # the useful identifier is almost always the first line or a classifier.
    classifier = _classifier_licence(pkg)
    for key in ("license_expression", "license"):
        value = pkg.get(key)
        if isinstance(value, str) and value.strip():
            return _first_line(value) if classifier is None else classifier
    return classifier


def classify(licence: str | None) -> list[dict]:
    if not licence:
        return []
    return [
        {"family": family, "note": note}
        for pattern, family, note in COPYLEFT
        if pattern.search(licence)
    ]


def main() -> int:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    packages = manifest["packages"]
    buckets: collections.Counter[str] = collections.Counter()
    unknown: list[dict] = []
    copyleft: list[dict] = []
    rows: list[dict] = []

    for pkg in packages:
        licence = licence_of(pkg)
        resolved = UPSTREAM_OVERRIDES.get(pkg["name"])
        if licence is None and resolved:
            licence = resolved["licence"]
        buckets[licence or "(no licence metadata)"] += 1
        flags = classify(licence)
        row = {
            "name": pkg["name"],
            "version": pkg["version"],
            "licence": licence,
            "licence_source": "upstream-repository" if licence and resolved else ("wheel-metadata" if licence else None),
            "licence_evidence": resolved["source"] if licence and resolved else None,
            "classifiers": pkg.get("classifiers_license") or [],
            "copyleft": flags,
            "locally_built": pkg.get("locally_built", False),
            "sha256": pkg.get("sha256"),
            "sha256_matches_pypi": pkg.get("sha256_matches_pypi"),
            "requires_python": pkg.get("requires_python"),
        }
        rows.append(row)
        if licence is None:
            unknown.append({"name": pkg["name"], "version": pkg["version"]})
        if flags:
            copyleft.append({"name": pkg["name"], "version": pkg["version"], "licence": licence, "flags": flags})

    report = {
        "generated_from": str(MANIFEST.relative_to(ROOT)).replace("\\", "/"),
        "package_count": len(packages),
        "licence_buckets": dict(buckets.most_common()),
        "missing_licence_metadata": unknown,
        "copyleft_packages": copyleft,
        "locally_built_packages": [r["name"] for r in rows if r["locally_built"]],
        "packages": rows,
    }
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"packages: {len(packages)}")
    print(f"missing licence metadata: {len(unknown)}")
    for item in unknown:
        print(f"  - {item['name']} {item['version']}")
    print(f"copyleft-flagged: {len(copyleft)}")
    for item in copyleft:
        families = ", ".join(sorted({f['family'] for f in item['flags']}))
        print(f"  - {item['name']} {item['version']}: {item['licence']} [{families}]")
    print("top licences:")
    for licence, count in buckets.most_common(12):
        print(f"  {count:4d}  {licence}")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
