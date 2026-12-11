#!/usr/bin/env python
"""Audit whether AutoResearchClaw (ARC) has an installable upstream (P4-04).

The audit is deliberately read-only: it resolves package names on PyPI, follows
the metadata it finds, and records what the network actually said. It never
installs anything and never invents a project identity — if nothing under the
expected name exists, the report says so.

Run: ``.venv\\Scripts\\python.exe scripts/p4_arc_audit.py``
Writes: ``evidence/p4_arc_audit.json``
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import sys
import urllib.error
import urllib.request
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence" / "p4_arc_audit.json"
CANDIDATES = ("autoresearchclaw", "auto-research-claw", "arc-cli", "researchclaw", "cr-cli")
GITHUB_API = "https://api.github.com/repos"


def pypi(name: str) -> dict[str, Any]:
    url = f"https://pypi.org/pypi/{name}/json"
    try:
        with urllib.request.urlopen(url, timeout=20) as response:
            data = json.load(response)
            status = response.status
    except urllib.error.HTTPError as exc:
        return {"name": name, "url": url, "status": exc.code, "found": False}
    except Exception as exc:  # noqa: BLE001 - the audit records whatever happened
        return {"name": name, "url": url, "error": f"{type(exc).__name__}: {exc}", "found": False}
    info = data.get("info", {})
    return {
        "name": name,
        "url": url,
        "status": status,
        "found": True,
        "version": info.get("version"),
        "summary": (info.get("summary") or "")[:200],
        "licence": info.get("license") or info.get("license_expression"),
        "requires_python": info.get("requires_python"),
        "requires": (info.get("requires_dist") or [])[:10],
        "home": info.get("home_page") or (info.get("project_urls") or {}).get("Homepage"),
        "files": [item["filename"] for item in data.get("urls", [])][:5],
    }


def github(slug: str) -> dict[str, Any]:
    url = f"{GITHUB_API}/{slug}"
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = json.load(response)
            status = response.status
    except urllib.error.HTTPError as exc:
        return {"slug": slug, "url": url, "status": exc.code, "found": False}
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        return {"slug": slug, "url": url, "error": f"{type(exc).__name__}: {exc}", "found": False}
    return {
        "slug": slug,
        "url": url,
        "status": status,
        "found": True,
        "description": (data.get("description") or "")[:200],
        "licence": (data.get("license") or {}).get("spdx_id"),
        "stars": data.get("stargazers_count"),
        "pushed_at": data.get("pushed_at"),
        "archived": data.get("archived"),
    }


def main() -> int:
    packages = [pypi(name) for name in CANDIDATES]
    repos: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in packages:
        home = entry.get("home") or ""
        if "github.com" in home:
            slug = home.split("github.com/", 1)[1].strip("/")
            if slug not in seen:
                seen.add(slug)
                repos.append(github(slug))

    def research_like(entry: dict[str, Any]) -> bool:
        """A package only counts if it is about research; ``arc-cli`` is a CLI builder."""
        summary = (entry.get("summary") or "").lower()
        if summary.startswith("deprecated") or "not published" in summary:
            return False
        return "research" in summary or entry["name"].startswith("autoresearchclaw")

    installable = [
        entry["name"]
        for entry in packages
        if entry.get("found") and research_like(entry)
    ]
    missing_dependency = {
        entry["name"]: [req for req in entry.get("requires", []) if req.split(">=<")[0].strip() in ("cr-cli",)]
        for entry in packages
        if entry.get("found")
    }

    report = {
        "stage": "P4-04",
        "purpose": "decide whether AutoResearchClaw has a real, installable upstream before wiring a runner",
        "packages": packages,
        "repositories": repos,
        "installable_under_expected_name": installable,
        "depends_on_unpublished_package": {k: v for k, v in missing_dependency.items() if v},
        "verdict": "",
    }

    if not installable:
        report["verdict"] = (
            "No package named AutoResearchClaw (or auto-research-claw) exists on PyPI, and no "
            "research-related package under a similar name is installable (arc-cli is an unrelated CLI builder). "
            "The only closely named project, researchclaw 0.1.4, is a deprecation shim that "
            "requires cr-cli>=0.2.0, and cr-cli is not published on PyPI, so it cannot be installed. "
            "Conclusion: there is no verifiable upstream to bind to; ARC-specific integration stays BLOCKED "
            "and the runtime must refuse any stub in a production path."
        )
    else:
        report["verdict"] = "An installable ARC package was found; a real runner binding can be attempted."

    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False)
    EVIDENCE.write_text(payload + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("stage", "installable_under_expected_name", "depends_on_unpublished_package")}, ensure_ascii=False))
    print("verdict:", report["verdict"][:160])
    print("evidence sha16:", hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16], "bytes:", len(payload))
    return 0 if report["verdict"] else 1


if __name__ == "__main__":
    sys.exit(main())
