"""Release-readiness gate A: every shipped component carries its licence text.

Nine Python components declare a licence in their metadata but ship no text inside their
own distribution. ``third_party/licences`` holds the original bytes for each, with a
provenance record. This gate proves three things and refuses to claim more:

1. the SBOM reports zero components without licence text;
2. every curated text matches the sha256 recorded when it was fetched (so nothing was
   edited after collection);
3. a real silent install of the packaged build lands those texts in the install folder,
   byte for byte.

It never edits a licence and it never marks a missing text as present.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
CURATED = ROOT / "third_party" / "licences"
SBOM = ROOT / "evidence" / "p7_sbom.json"
OUT = ROOT / "evidence" / "p7_licences.json"

EXPECTED = {
    "browser-use-sdk": "3.12.1",
    "fastmcp-slim": "3.4.11",
    "func_timeout": "4.3.5",
    "openhands-sdk": "1.60.1",
    "openhands-tools": "1.60.1",
    "opentelemetry-semantic-conventions-ai": "0.4.13",
    "sqlite-vec": "0.1.9",
    "tokenizers": "0.23.3",
    "tom-swe": "1.0.3",
}


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def curated_inventory() -> list[dict]:
    rows = []
    for name, version in sorted(EXPECTED.items()):
        folder = CURATED / name
        record: dict = {}
        provenance = folder / "PROVENANCE.json"
        if provenance.is_file():
            record = json.loads(provenance.read_text(encoding="utf-8"))
        texts = sorted(
            path for path in folder.iterdir() if path.is_file() and path.name != "PROVENANCE.json"
        ) if folder.is_dir() else []
        rows.append(
            {
                "component": name,
                "version": version,
                "declaredVersion": record.get("version"),
                "licence": record.get("licence"),
                "method": record.get("method"),
                "repository": record.get("repository"),
                "repositoryRef": record.get("repositoryRef"),
                "repositoryRefKind": record.get("repositoryRefKind"),
                "note": record.get("note") or "",
                "sources": record.get("sources") or [],
                "files": [
                    {
                        "file": text.name,
                        "bytes": text.stat().st_size,
                        "sha256": sha256(text),
                        "recordedSha256": next(
                            (
                                item.get("sha256")
                                for item in record.get("files") or []
                                if item.get("file") == text.name
                            ),
                            None,
                        ),
                    }
                    for text in texts
                ],
            }
        )
    return rows


def main() -> int:
    checks: dict[str, bool] = {}
    detail: dict = {}

    bom = json.loads(SBOM.read_text(encoding="utf-8"))
    missing = bom["redistribution"]["missingLicenceText"]
    curated_used = bom["redistribution"].get("curatedLicenceText") or {}
    checks["sbom_reports_no_missing_licence_text"] = missing == []
    detail["sbom"] = {
        "components": bom["counts"]["total"],
        "missingLicenceText": missing,
        "curatedLicenceText": curated_used,
    }

    inventory = curated_inventory()
    intact = [
        row
        for row in inventory
        if row["files"]
        and all(item["sha256"] == item["recordedSha256"] for item in row["files"])
        and all(item["bytes"] > 500 for item in row["files"])
    ]
    checks["every_curated_text_matches_its_record"] = len(intact) == len(EXPECTED)
    checks["every_curated_component_has_a_text"] = all(row["files"] for row in inventory)
    detail["components"] = inventory

    sys.path.insert(0, str(ROOT))
    from apps.desktop.scripts import p7_installer as installer  # noqa: PLC0415 - repo script

    receipt = installer.build()
    packaged = installer.package(build_receipt=receipt)
    packaged_components = {
        name.split("/")[2] for name in packaged["licenceTexts"] if name.startswith("licences/third-party/")
    }
    checks["package_contains_all_nine_texts"] = packaged_components == set(EXPECTED)
    checks["package_has_third_party_notices"] = "licences/THIRD-PARTY-NOTICES.txt" in packaged["files"]
    detail["package"] = {
        key: packaged[key]
        for key in ("folder", "archive", "archiveBytes", "archiveSha16", "fileCount", "setupSha256")
    }
    detail["package"]["licenceTexts"] = packaged["licenceTexts"]

    install_root = pathlib.Path(tempfile.mkdtemp(prefix="rf-install-", dir=str(ROOT / ".work")))
    install_dir = install_root / "app"
    log = install_root / "setup.log"
    setup = pathlib.Path(packaged["folder"]) / "ResearchForgeSetup.exe"
    finished = subprocess.run(
        [str(setup), "--silent", "--dir", str(install_dir), "--log", str(log)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    installed = install_dir / "licences"
    landed = sorted(
        path.relative_to(installed).as_posix()
        for path in installed.rglob("*")
        if path.is_file() and "third-party" in path.as_posix()
    ) if installed.is_dir() else []
    installed_texts = [name for name in landed if not name.endswith("PROVENANCE.json")]
    checks["install_exit_zero"] = finished.returncode == 0
    installed_components = {name.split("/")[1] for name in installed_texts}
    checks["install_lands_every_licence_text"] = installed_components == set(EXPECTED)
    checks["install_lands_third_party_notices"] = (installed / "THIRD-PARTY-NOTICES.txt").is_file()
    checks["install_lands_sbom"] = (installed / "sbom.json").is_file()

    byte_identical = True
    pairs = []
    for name in installed_texts:
        component, filename = name.split("/")[1], name.split("/")[2]
        source = CURATED / component / filename
        target = installed / "third-party" / component / filename
        same = source.is_file() and target.is_file() and sha256(source) == sha256(target)
        byte_identical = byte_identical and same
        pairs.append({"component": component, "file": filename, "identical": same})
    checks["installed_texts_are_byte_identical"] = byte_identical
    detail["install"] = {
        "dir": str(install_dir),
        "exitCode": finished.returncode,
        "stdoutTail": (finished.stdout or "").strip()[-400:],
        "stderrTail": (finished.stderr or "").strip()[-400:],
        "logTail": log.read_text(encoding="utf-8", errors="replace")[-600:] if log.is_file() else "",
        "texts": pairs,
    }

    ok = all(checks.values())
    payload = {
        "ok": ok,
        "checks": checks,
        "detail": detail,
        "notes": [
            "licence texts are copied from the upstream archive, the tagged source tree or, "
            "when neither ships one, from the SPDX licence list; PROVENANCE.json records which",
            "func_timeout 4.3.5 declares LGPLv2 in metadata but its sdist ships the LGPL v3 text; "
            "the file is shipped verbatim and the discrepancy is reported, not corrected",
            "browser-use-sdk 3.12.1 and tom-swe 1.0.3 publish no licence file at all: their MIT "
            "text is the SPDX canonical one and the copyright line still needs the rights holder",
        ],
    }
    OUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    digest = hashlib.sha256(OUT.read_bytes()).hexdigest()[:16]
    print(json.dumps({"ok": ok, "checks": checks, "sha16": digest, "archiveSha16": packaged["archiveSha16"]}, ensure_ascii=False))
    for key, value in checks.items():
        if not value:
            print(f"FAILED: {key}", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
