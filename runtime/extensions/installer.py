"""Installing a skill package: hash-pinned, staged, atomic, and hostile-archive safe.

Nothing in here executes package content. The installer answers four questions in order:

1. *Is this the bytes I reviewed?* The archive must match an expected SHA-256.
2. *Does the archive try to escape?* Zip-slip (``..``), absolute paths, drive letters,
   symlink entries and Windows path separators are rejected before anything is written.
3. *Is it a bomb?* Per-file, total-size, entry-count and compression-ratio limits are
   enforced from the archive's own headers, so a 42.zip style package fails cheaply.
4. *Is this the pinned version?* The manifest version must equal the pin.

Only then is the staged directory moved into the skills root with ``os.replace`` so a
failed install never leaves a half-populated skill behind.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from .model import SHA256_RE
from .skills import SKILL_FILE, SkillError, load_skill

MAX_ENTRIES = 400
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_TOTAL_BYTES = 32 * 1024 * 1024
MAX_RATIO = 200.0
RECEIPT = ".install.json"


def _read_receipt(destination: Path) -> InstallReceipt | None:
    """Load the receipt written beside an installed skill, if it is still readable."""

    record = destination / RECEIPT
    if not record.is_file():
        return None
    try:
        data = json.loads(record.read_text(encoding="utf-8"))
        return InstallReceipt(
            skill_id=str(data["skillId"]),
            version=str(data["version"]),
            sha256=str(data["sha256"]),
            files=int(data["files"]),
            bytes=int(data["bytes"]),
            installed_at=str(data["installedAt"]),
            path=str(data["path"]),
            pinned=str(data["pinned"]),
        )
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None


class InstallError(RuntimeError):
    """The package cannot be installed; the message names the reason."""


@dataclass
class InstallReceipt:
    skill_id: str
    version: str
    sha256: str
    files: int
    bytes: int
    installed_at: str
    path: str
    pinned: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "skillId": self.skill_id,
            "version": self.version,
            "sha256": self.sha256,
            "files": self.files,
            "bytes": self.bytes,
            "installedAt": self.installed_at,
            "path": self.path,
            "pinned": self.pinned,
        }


@dataclass
class SkillInstaller:
    skills_root: Path
    staging_root: Path
    installed: dict[str, InstallReceipt] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.skills_root = Path(self.skills_root)
        self.staging_root = Path(self.staging_root)
        self.skills_root.mkdir(parents=True, exist_ok=True)
        self.staging_root.mkdir(parents=True, exist_ok=True)

    # ---------------------------------------------------------------- staging

    def _safe_name(self, name: str) -> str:
        text = name.replace("\\", "/")
        if not text or "\x00" in text:
            raise InstallError(f"archive entry has an unusable name: {name!r}")
        if "\\" in name:
            raise InstallError(f"archive entry uses a Windows separator: {name!r}")
        path = PurePosixPath(text)
        if path.is_absolute() or text.startswith("/"):
            raise InstallError(f"archive entry is absolute: {name!r}")
        parts = [part for part in path.parts if part not in ("", ".")]
        if not parts:
            raise InstallError(f"archive entry is empty: {name!r}")
        for part in parts:
            if part == "..":
                raise InstallError(f"archive entry escapes the staging root: {name!r}")
            if ":" in part:
                raise InstallError(f"archive entry names a drive or stream: {name!r}")
        return "/".join(parts)

    def _check_limits(self, entries: list[zipfile.ZipInfo]) -> None:
        if len(entries) > MAX_ENTRIES:
            raise InstallError(f"archive has {len(entries)} entries (limit {MAX_ENTRIES})")
        total = 0
        for info in entries:
            if stat.S_ISLNK(info.external_attr >> 16):
                raise InstallError(f"archive contains a symlink entry: {info.filename!r}")
            if info.file_size > MAX_FILE_BYTES:
                raise InstallError(
                    f"{info.filename!r} unpacks to {info.file_size} bytes (limit {MAX_FILE_BYTES})"
                )
            total += info.file_size
            if total > MAX_TOTAL_BYTES:
                raise InstallError(f"archive unpacks to more than {MAX_TOTAL_BYTES} bytes")
            if info.compress_size and info.file_size / info.compress_size > MAX_RATIO:
                raise InstallError(f"{info.filename!r} expands more than {MAX_RATIO}x (zip bomb guard)")

    def stage(self, archive: Path, expected_sha256: str, *, label: str = "skill") -> Path:
        """Verify, then unpack into a fresh staging directory."""

        archive = Path(archive)
        if not SHA256_RE.match(expected_sha256 or ""):
            raise InstallError("an install needs a hex SHA-256 pin")
        data = archive.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != expected_sha256.lower():
            raise InstallError(f"archive hash {digest} does not match the pin {expected_sha256}")

        staged = self.staging_root / f"{label}-{digest[:12]}-{int(time.time() * 1000)}"
        if staged.exists():
            shutil.rmtree(staged, ignore_errors=True)
        staged.mkdir(parents=True)

        try:
            with zipfile.ZipFile(archive) as bundle:
                entries = bundle.infolist()
                self._check_limits(entries)
                for info in entries:
                    if info.is_dir():
                        continue
                    rel = self._safe_name(info.filename)
                    target = staged / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    base = staged.resolve()
                    if base not in target.resolve().parents and target.resolve() != base:
                        raise InstallError(f"archive entry would land outside staging: {info.filename!r}")
                    with bundle.open(info) as source, open(target, "wb") as sink:
                        remaining = MAX_FILE_BYTES + 1
                        while True:
                            chunk = source.read(64 * 1024)
                            if not chunk:
                                break
                            remaining -= len(chunk)
                            if remaining < 0:
                                raise InstallError(f"{info.filename!r} is larger than the file limit")
                            sink.write(chunk)
            for path in staged.rglob("*"):
                if path.is_symlink():
                    raise InstallError(f"extraction produced a symlink: {path.name}")
            if not (staged / SKILL_FILE).is_file():
                raise InstallError(f"the package has no {SKILL_FILE}")
        except (zipfile.BadZipFile, OSError) as error:
            shutil.rmtree(staged, ignore_errors=True)
            raise InstallError(f"could not read the archive: {type(error).__name__}: {error}") from error
        except InstallError:
            shutil.rmtree(staged, ignore_errors=True)
            raise
        return staged

    # --------------------------------------------------------------- install

    def install(
        self,
        archive: Path,
        expected_sha256: str,
        pinned_version: str,
        *,
        force: bool = False,
    ) -> InstallReceipt:
        staged = self.stage(archive, expected_sha256)
        try:
            document = load_skill(staged)
            if document.manifest.version != pinned_version:
                raise InstallError(
                    f"package version {document.manifest.version} does not match the pin {pinned_version}"
                )
            skill_id = document.manifest.extension_id()
            destination = self.skills_root / skill_id
            previous = self.installed.get(skill_id) or _read_receipt(destination)
            if destination.exists():
                if previous and previous.sha256 == document.sha256 and not force:
                    # Same reviewed bytes already on disk (a restart forgets the in-memory
                    # map, the receipt on disk does not): report success, rewrite nothing.
                    self.installed[skill_id] = previous
                    return previous
                if not force:
                    raise InstallError(f"{skill_id} is already installed; pass force to replace it")
                shutil.rmtree(destination)

            staging_destination = self.skills_root / f".incoming-{skill_id}"
            if staging_destination.exists():
                shutil.rmtree(staging_destination)
            shutil.copytree(staged, staging_destination)
            os.replace(staging_destination, destination)

            files = sum(1 for path in destination.rglob("*") if path.is_file())
            size = sum(path.stat().st_size for path in destination.rglob("*") if path.is_file())
            receipt = InstallReceipt(
                skill_id=skill_id,
                version=document.manifest.version,
                sha256=document.sha256,
                files=files,
                bytes=size,
                installed_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                path=str(destination),
                pinned=pinned_version,
            )
            (destination / RECEIPT).write_text(json.dumps(receipt.as_dict(), indent=2), encoding="utf-8")
            self.installed[skill_id] = receipt
            return receipt
        finally:
            shutil.rmtree(staged, ignore_errors=True)

    def uninstall(self, skill_id: str) -> bool:
        destination = self.skills_root / skill_id
        if not destination.is_dir():
            self.installed.pop(skill_id, None)
            return False
        shutil.rmtree(destination)
        self.installed.pop(skill_id, None)
        return True

    def receipts(self) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        if not self.skills_root.is_dir():
            return found
        for entry in sorted(self.skills_root.iterdir()):
            receipt = entry / RECEIPT
            if receipt.is_file():
                try:
                    found.append(json.loads(receipt.read_text(encoding="utf-8")))
                except json.JSONDecodeError:
                    found.append({"skillId": entry.name, "error": "unreadable receipt"})
        return found


__all__ = [
    "InstallError",
    "InstallReceipt",
    "MAX_ENTRIES",
    "MAX_FILE_BYTES",
    "MAX_TOTAL_BYTES",
    "RECEIPT",
    "SkillInstaller",
    "SkillError",
]
