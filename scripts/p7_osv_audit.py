"""P7-02: ask OSV what is wrong with the dependency closure this build actually ships.

Input is ``evidence/p7_sbom.json`` (P7-01), so the audit cannot drift from the SBOM.
Dependencies are locked by ``requirements.lock.txt`` (pip freeze) and
``apps/desktop/src-tauri/Cargo.lock``; both are hashed into the evidence so a later
audit can prove the tree did not change while the result was recorded.

Usage:  .venv\\Scripts\\python.exe scripts\\p7_osv_audit.py
"""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SBOM = ROOT / "evidence" / "p7_sbom.json"
OUT = ROOT / "evidence" / "p7_osv_audit.json"
LOCK = ROOT / "requirements.lock.txt"
CARGO_LOCK = ROOT / "apps" / "desktop" / "src-tauri" / "Cargo.lock"
BATCH = "https://api.osv.dev/v1/querybatch"
VULN = "https://api.osv.dev/v1/vulns/{id}"
USER_AGENT = "ResearchForge-SBOM-Audit/1.0"

#: OSV names ecosystems differently from our SBOM; the API rejects anything else with
#: `rpc error: code = InvalidArgument desc = invalid ecosystem`.
OSV_ECOSYSTEM = {"pypi": "PyPI", "cargo": "crates.io", "npm": "npm"}


def _post(url: str, payload: dict) -> dict:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json", "User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read().decode("utf-8"))


def _get(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def _sha256(path: Path) -> str | None:
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _severity(detail: dict) -> str:
    for entry in detail.get("severity") or []:
        score = entry.get("score", "")
        if score.startswith("CVSS:"):
            return entry.get("type") or "CVSS"
    database = (detail.get("database_specific") or {}).get("severity")
    return str(database or "unknown")


def main() -> int:
    if not SBOM.exists():
        raise SystemExit("run scripts/p7_sbom.py first: evidence/p7_sbom.json is missing")
    components = json.loads(SBOM.read_text(encoding="utf-8"))["components"]
    queries = []
    indexed = []
    for component in components:
        if component["ecosystem"] not in ("pypi", "cargo", "npm"):
            continue
        queries.append(
            {
                "package": {"ecosystem": OSV_ECOSYSTEM[component["ecosystem"]], "name": component["name"]},
                "version": component["version"],
            }
        )
        indexed.append(component)

    hits: list[dict] = []
    batches = 0
    for start in range(0, len(queries), 200):
        chunk = queries[start : start + 200]
        try:
            response = _post(BATCH, {"queries": chunk})
        except (urllib.error.URLError, TimeoutError) as error:  # pragma: no cover - network
            raise SystemExit(f"OSV batch query failed: {error}") from error
        batches += 1
        results = response.get("results") or []
        for offset, result in enumerate(results):
            for vuln in result.get("vulns") or []:
                component = indexed[start + offset]
                hits.append(
                    {
                        "id": vuln.get("id"),
                        "modified": vuln.get("modified"),
                        "package": component["name"],
                        "version": component["version"],
                        "ecosystem": component["ecosystem"],
                    }
                )

    details: dict[str, dict] = {}
    for hit in hits:
        identifier = hit["id"]
        if identifier in details:
            continue
        try:
            details[identifier] = _get(VULN.format(id=identifier))
        except (urllib.error.URLError, TimeoutError) as error:  # pragma: no cover - network
            details[identifier] = {"error": str(error)}

    for hit in hits:
        detail = details.get(hit["id"]) or {}
        hit["summary"] = (detail.get("summary") or "")[:200]
        hit["severity"] = _severity(detail)
        hit["aliases"] = detail.get("aliases") or []
        fixed = []
        for affected in detail.get("affected") or []:
            for entry in affected.get("ranges") or []:
                for event in entry.get("events") or []:
                    if event.get("fixed"):
                        fixed.append(event["fixed"])
        hit["fixedIn"] = sorted(set(fixed))

    pypi_hits = [h for h in hits if h["ecosystem"] == "pypi"]
    cargo_hits = [h for h in hits if h["ecosystem"] == "cargo"]
    npm_hits = [h for h in hits if h["ecosystem"] == "npm"]
    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "source": BATCH,
        "queriedComponents": len(queries),
        "batches": batches,
        "counts": {
            "advisories": len(hits),
            "distinctAdvisories": len(details),
            "pypi": len(pypi_hits),
            "cargo": len(cargo_hits),
            "npm": len(npm_hits),
            "packagesWithAdvisories": sorted({h["package"] for h in hits}),
        },
        "findings": hits,
        "lock": {
            "requirementsLock": {"path": str(LOCK.relative_to(ROOT)), "sha256": _sha256(LOCK)},
            "cargoLock": {"path": str(CARGO_LOCK.relative_to(ROOT)), "sha256": _sha256(CARGO_LOCK)},
        },
        "interpretation": (
            "A finding is a published advisory against a version range; it is not proof of "
            "exploitability in this product. Every entry records fixedIn so the upgrade path is "
            "auditable. Advisories without a fix must be mitigated in code or accepted in writing."
        ),
    }
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        json.dumps(
            {
                "ok": True,
                "out": str(OUT.relative_to(ROOT)),
                "queried": len(queries),
                "advisories": len(hits),
                "distinct": len(details),
                "packages": payload["counts"]["packagesWithAdvisories"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
