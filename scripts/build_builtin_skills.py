"""Freeze the built-in skill directories into reproducible archives plus a hash manifest.

The manifest is what makes "install the reviewed package" a verifiable statement: the
installer will only accept an archive whose SHA-256 equals the pinned value, and the pin
is produced here from the exact bytes that were reviewed in Git.

Timestamps inside the archive are fixed so that rebuilding on another machine yields the
same digest; without that, every rebuild would change the hash and the pin would be
useless.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BUILTIN = REPO / "runtime" / "skills" / "builtin"
DIST = REPO / "runtime" / "skills" / "dist"
MANIFEST = BUILTIN / "manifest.json"
FIXED_TIME = (1980, 1, 1, 0, 0, 0)
SKIP = {"manifest.json"}


def package_files(root: Path) -> list[Path]:
    files = [
        path
        for path in sorted(root.rglob("*"))
        if path.is_file()
        and path.name not in SKIP
        and not path.name.startswith(".")
        # Never package interpreter byproducts: they are machine-specific and would
        # change the archive hash depending on whether the source was ever imported.
        and "__pycache__" not in path.parts
        and path.suffix != ".pyc"
    ]
    return files


def build_one(root: Path) -> dict[str, object]:
    DIST.mkdir(parents=True, exist_ok=True)
    archive = DIST / f"{root.name}.zip"
    files = package_files(root)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in files:
            info = zipfile.ZipInfo(path.relative_to(root).as_posix(), date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            bundle.writestr(info, path.read_bytes())
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()

    manifest_text = (root / "SKILL.md").read_text(encoding="utf-8")
    version = ""
    for line in manifest_text.splitlines():
        if line.startswith("version:"):
            version = line.split(":", 1)[1].strip()
            break
    return {
        "name": root.name,
        "version": version,
        "sha256": digest,
        "files": [path.relative_to(root).as_posix() for path in files],
        "archive": archive.relative_to(REPO).as_posix(),
        "bytes": archive.stat().st_size,
    }


def main() -> int:
    packages = []
    for entry in sorted(BUILTIN.iterdir()):
        if entry.is_dir() and (entry / "SKILL.md").is_file():
            packages.append(build_one(entry))
    MANIFEST.write_text(
        json.dumps({"generatedBy": "scripts/build_builtin_skills.py", "packages": packages}, indent=2) + "\n",
        encoding="utf-8",
    )
    for item in packages:
        print(f"{item['name']} {item['version']} {item['sha256'][:16]} {item['bytes']} bytes")
    print(f"manifest: {MANIFEST.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
