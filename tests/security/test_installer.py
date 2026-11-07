"""P2-04/P2-05: hash-pinned staging, atomic install, and hostile-archive defence."""

from __future__ import annotations

import hashlib
import io
import stat
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runtime.extensions.installer import (  # noqa: E402
    MAX_FILE_BYTES,
    MAX_TOTAL_BYTES,
    InstallError,
    SkillInstaller,
)

MANIFEST = """---
name: Literature Review
description: Summarise papers with citations.
version: 1.2.0
author: researchforge
licence: MIT
scripts:
  - scripts/collect.py
---
# Literature review

Read the papers.
"""


def _archive(path: Path, members: dict[str, bytes], *, symlink: str | None = None) -> str:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name, payload in members.items():
            bundle.writestr(name, payload)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            bundle.writestr(info, "C:/Windows/System32")
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest()


def _good_members() -> dict[str, bytes]:
    return {
        "SKILL.md": MANIFEST.encode("utf-8"),
        "references/checklist.md": b"# checklist\n",
        "scripts/collect.py": b"print('collect')\n",
    }


def _installer(scratch: Path) -> SkillInstaller:
    return SkillInstaller(scratch / "skills", scratch / "staging")


def test_valid_package_installs_with_receipt(scratch: Path) -> None:
    archive = scratch / "skill.zip"
    digest = _archive(archive, _good_members())
    installer = _installer(scratch)

    receipt = installer.install(archive, digest, "1.2.0")

    assert receipt.skill_id == "skill.literature-review"
    assert receipt.version == "1.2.0"
    assert receipt.pinned == "1.2.0"
    assert receipt.files == 3  # SKILL.md, checklist.md, collect.py (the receipt is written after counting)
    installed = scratch / "skills" / "skill.literature-review"
    assert (installed / "SKILL.md").is_file()
    assert (installed / "scripts" / "collect.py").is_file()
    assert installer.receipts()[0]["sha256"] == receipt.sha256
    assert not list((scratch / "staging").iterdir())


def test_hash_pin_mismatch_is_refused(scratch: Path) -> None:
    archive = scratch / "skill.zip"
    _archive(archive, _good_members())
    installer = _installer(scratch)

    with pytest.raises(InstallError, match="does not match the pin"):
        installer.install(archive, "0" * 64, "1.2.0")

    assert not list((scratch / "skills").iterdir())


@pytest.mark.parametrize(
    "name",
    ["../escape.txt", "/absolute.txt", "C:/windows/evil.txt", "nested\\..\\..\\win.txt", "a/../../b.txt"],
)
def test_zip_slip_and_absolute_entries_are_refused(scratch: Path, name: str) -> None:
    archive = scratch / "evil.zip"
    digest = _archive(archive, {**({"SKILL.md": MANIFEST.encode()}), name: b"pwned"})
    installer = _installer(scratch)

    with pytest.raises(InstallError):
        installer.install(archive, digest, "1.2.0")

    assert not (scratch / "escape.txt").exists()
    assert not list((scratch / "skills").iterdir())


def test_symlink_entry_is_refused(scratch: Path) -> None:
    archive = scratch / "link.zip"
    digest = _archive(archive, {"SKILL.md": MANIFEST.encode()}, symlink="scripts/link.py")
    installer = _installer(scratch)

    with pytest.raises(InstallError, match="symlink"):
        installer.install(archive, digest, "1.2.0")


def test_oversized_member_is_refused_before_extraction(scratch: Path) -> None:
    archive = scratch / "bomb.zip"
    big = b"\0" * (MAX_FILE_BYTES + 1)
    digest = _archive(archive, {"SKILL.md": MANIFEST.encode(), "blob.bin": big})
    installer = _installer(scratch)

    with pytest.raises(InstallError, match="unpacks to"):
        installer.install(archive, digest, "1.2.0")

    assert not list((scratch / "skills").iterdir())


def test_compression_ratio_bomb_is_refused(scratch: Path) -> None:
    archive = scratch / "ratio.zip"
    payload = b"a" * (2 * 1024 * 1024)  # deflates far beyond the 200x guard
    digest = _archive(archive, {"SKILL.md": MANIFEST.encode(), "pad.txt": payload})
    installer = _installer(scratch)

    with pytest.raises(InstallError):
        installer.install(archive, digest, "1.2.0")


def test_total_size_budget_is_enforced(scratch: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import runtime.extensions.installer as module

    monkeypatch.setattr(module, "MAX_TOTAL_BYTES", 1024)
    archive = scratch / "total.zip"
    digest = _archive(archive, {"SKILL.md": MANIFEST.encode(), "pad.txt": b"x" * 4096})
    installer = _installer(scratch)

    with pytest.raises(InstallError, match="more than"):
        installer.install(archive, digest, "1.2.0")


def test_version_pin_mismatch_leaves_nothing_behind(scratch: Path) -> None:
    archive = scratch / "skill.zip"
    digest = _archive(archive, _good_members())
    installer = _installer(scratch)

    with pytest.raises(InstallError, match="does not match the pin"):
        installer.install(archive, digest, "9.9.9")

    assert not list((scratch / "skills").iterdir())


def test_reinstall_is_idempotent_and_force_replaces(scratch: Path) -> None:
    archive = scratch / "skill.zip"
    digest = _archive(archive, _good_members())
    installer = _installer(scratch)
    first = installer.install(archive, digest, "1.2.0")
    second = installer.install(archive, digest, "1.2.0")

    assert second.installed_at == first.installed_at  # same receipt, nothing rewritten

    changed = scratch / "skill2.zip"
    changed_manifest = MANIFEST.replace("Read the papers.", "Read the papers twice.")
    digest2 = _archive(changed, {**_good_members(), "SKILL.md": changed_manifest.encode()})
    with pytest.raises(InstallError, match="already installed"):
        installer.install(changed, digest2, "1.2.0")

    third = installer.install(changed, digest2, "1.2.0", force=True)
    assert third.sha256 != first.sha256
    assert (scratch / "skills" / "skill.literature-review" / "SKILL.md").read_text(encoding="utf-8").endswith(
        "Read the papers twice.\n"
    )


def test_uninstall_removes_the_tree(scratch: Path) -> None:
    archive = scratch / "skill.zip"
    digest = _archive(archive, _good_members())
    installer = _installer(scratch)
    installer.install(archive, digest, "1.2.0")

    assert installer.uninstall("skill.literature-review") is True
    assert installer.uninstall("skill.literature-review") is False
    assert not (scratch / "skills" / "skill.literature-review").exists()


def test_package_without_manifest_is_refused(scratch: Path) -> None:
    archive = scratch / "nomanifest.zip"
    digest = _archive(archive, {"readme.md": b"# nothing here\n"})
    installer = _installer(scratch)

    with pytest.raises(InstallError, match="SKILL.md"):
        installer.install(archive, digest, "1.2.0")
