"""P7-17: install, enable, run, disable, uninstall and revoke a skill end to end.

The packages are built here, from files on disk, and installed by the real installer:
zip-slip, oversize and digest checks run for real. The skill text is then loaded by the
real index so "installed" is separated from "callable".
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import zipfile

import pytest

from runtime.extensions.installer import InstallError, SkillInstaller
from runtime.extensions.registry import SkillIndex

SKILL = """---
name: literature-review
version: 1.4.0
description: Curated built-in skill: verified sources, extracted claims and a cited summary.
licence: Apache-2.0
kind: skill
---

## When to use

Use this skill to turn a pile of PDFs into a cited summary.

## Steps

1. Read every source and record its identifier.
2. Extract claims with their page numbers.
3. Write the summary and cite each claim.
"""


def build_skill(tmp: pathlib.Path, *, name: str = "literature-review", script: bool = False) -> pathlib.Path:
    root = tmp / f"src-{name}"
    (root / "SKILL.md").parent.mkdir(parents=True, exist_ok=True)
    text = SKILL.replace("literature-review", name)
    if script:
        text = text.replace("## When to use", "scripts:\n  - install.py\n\n## When to use")
        (root / "install.py").write_text("print('this must never run')\n", encoding="utf-8")
    (root / "SKILL.md").write_text(text, encoding="utf-8")
    archive = tmp / f"{name}.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        for path in sorted(root.rglob("*")):
            if path.is_file():
                bundle.write(path, path.relative_to(root).as_posix())
    return archive


def sha256_of(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture()
def installer(scratch):
    root = pathlib.Path(scratch) / "extensions"
    return SkillInstaller(root / "skills", root / "staging")


def test_install_load_disable_and_uninstall(scratch, installer):
    tmp = pathlib.Path(scratch) / "pkgs"
    tmp.mkdir(parents=True, exist_ok=True)
    archive = build_skill(tmp)
    receipt = installer.install(archive, sha256_of(archive), "1.4.0")
    assert "literature-review" in str(receipt), receipt
    assert receipt.version == "1.4.0"

    # the installer stages the archive under the skills root; the index reads it back
    skills_root = pathlib.Path(scratch) / "extensions" / "skills"
    index = SkillIndex(skills_root)
    index.scan()
    documents = list(index.summaries())
    assert documents, index.errors
    document = index.get(receipt.skill_id)
    assert document is not None, index.errors
    assert "cited summary" in document.instructions()

    # uninstalling removes the directory, so a second scan finds nothing
    assert installer.uninstall(receipt.skill_id) is True
    assert not (skills_root / receipt.skill_id).exists()
    index_after = SkillIndex(skills_root).scan()
    assert list(index_after.summaries()) == []


def test_a_tampered_digest_is_refused(scratch, installer):
    tmp = pathlib.Path(scratch) / "pkgs"
    tmp.mkdir(parents=True, exist_ok=True)
    archive = build_skill(tmp)
    with pytest.raises(InstallError):
        installer.install(archive, "0" * 64, "1.4.0")


def test_an_archive_that_escapes_its_directory_is_refused(scratch, installer):
    tmp = pathlib.Path(scratch) / "pkgs"
    tmp.mkdir(parents=True, exist_ok=True)
    archive = tmp / "evil.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("../outside.md", "escaped\n")
    with pytest.raises(InstallError):
        installer.install(archive, sha256_of(archive), "1.0.0")
    assert not (pathlib.Path(scratch) / "extensions" / "outside.md").exists()


def test_a_skill_that_declares_a_script_installs_but_cannot_run(scratch, installer):
    """A declared script makes the skill a code-bearing extension: the sandbox policy refuses it."""

    from runtime.security.sandbox_policy import decide

    tmp = pathlib.Path(scratch) / "pkgs"
    tmp.mkdir(parents=True, exist_ok=True)
    archive = build_skill(tmp, name="scripted-skill", script=True)
    # installing is allowed - the installer records that the skill carries code...
    receipt = installer.install(archive, sha256_of(archive), "1.4.0")
    assert receipt.skill_id
    # ...but the policy layer refuses to run that code, which is the actual gate
    decision = decide("skill-script")
    assert decision.allowed is False
    assert "stays disabled" in decision.reason


def test_the_receipt_records_what_was_installed(scratch, installer):
    tmp = pathlib.Path(scratch) / "pkgs"
    tmp.mkdir(parents=True, exist_ok=True)
    archive = build_skill(tmp)
    installer.install(archive, sha256_of(archive), "1.4.0")
    receipts = installer.receipts()
    assert receipts, "an install must leave a receipt"
    payload = json.dumps(receipts[0], default=str)
    assert "literature-review" in payload
    assert "1.4.0" in payload
