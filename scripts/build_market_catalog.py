"""Build the signed market catalogue from the packaged built-in skills.

The publisher key lives outside the repository (``.tools/market-key.txt`` by default) and is
never committed; the catalogue it signs ships with the build, and the harness verifies it on
load. Run with ``--key-file`` elsewhere for a real release.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from runtime.market.registry import RegistryEntry, sign_catalog  # noqa: E402

DIST = REPO / "runtime" / "skills" / "dist"


def build(key: str) -> dict:
    entries: list[RegistryEntry] = []
    for archive in sorted(DIST.glob("*.zip")):
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        name = archive.stem
        entries.append(
            RegistryEntry(
                id=f"skill.{name}",
                name=name.replace("-", " ").title(),
                version="1.0.0",
                publisher="ResearchForge",
                licence="Apache-2.0",
                digest=digest,
                archive=archive.name,
                description="Curated built-in skill: verified sources, extracted claims and a cited summary.",
                category="research",
                permissions=["files.read"],
            )
        )
    return {
        "version": 1,
        "entries": [entry.describe() for entry in entries],
        "signature": sign_catalog(entries, key),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--key-file", default=str(REPO / ".tools" / "market-key.txt"))
    parser.add_argument("--out", default=str(DIST / "catalog.json"))
    args = parser.parse_args()
    key_file = Path(args.key_file)
    if not key_file.is_file():
        print(f"no publisher key at {key_file}", file=sys.stderr)
        return 2
    key = key_file.read_text(encoding="utf-8").strip()
    payload = build(key)
    out = Path(args.out)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {out} with {len(payload['entries'])} entries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
