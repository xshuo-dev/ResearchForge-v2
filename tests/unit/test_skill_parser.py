"""P2-02/P2-03: a SKILL.md parser that refuses hostile manifests and reads lazily."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runtime.extensions.skills import (  # noqa: E402
    HEAD_BYTES,
    MAX_BODY_BYTES,
    SkillError,
    SkillIndex,
    build_manifest,
    load_skill,
    parse_front_matter,
)

GOOD = """---
name: Literature Review
description: Summarise a folder of papers with citations.
version: 1.2.0
author: researchforge
licence: MIT
references:
  - references/checklist.md
scripts:
  - scripts/collect.py
---
# Literature review

Read every paper, then answer.
"""


def _write(scratch: Path, text: str, name: str = "literature") -> Path:
    root = scratch / name
    (root / "references").mkdir(parents=True, exist_ok=True)
    (root / "scripts").mkdir(parents=True, exist_ok=True)
    (root / "references" / "checklist.md").write_text("# checklist\n", encoding="utf-8")
    (root / "scripts" / "collect.py").write_text("print('hi')\n", encoding="utf-8")
    (root / "SKILL.md").write_text(text, encoding="utf-8")
    return root


def test_valid_manifest_is_parsed(scratch: Path) -> None:
    document = load_skill(_write(scratch, GOOD))

    assert document.manifest.name == "Literature Review"
    assert document.manifest.version == "1.2.0"
    assert document.manifest.licence == "MIT"
    assert document.manifest.references == ("references/checklist.md",)
    assert document.manifest.scripts == ("scripts/collect.py",)
    assert document.manifest.extension_id() == "skill.literature-review"
    assert "SKILL.md" in document.files
    assert document.sha256 == document.summary()["sha256"]
    assert document.summary()["instructionsLoaded"] is False


def test_body_loads_on_demand_only(scratch: Path) -> None:
    """A 300 KiB body must not be read while building the index (P2-03)."""

    body = "# big skill\n\n" + ("reference line\n" * 20_000)
    root = _write(scratch, GOOD + body, name="big")

    index = SkillIndex(scratch).scan()

    assert len(index) == 1
    summary = index.summaries()[0]
    assert summary["instructionsLoaded"] is False
    assert summary["description"].startswith("Summarise")

    text = index.instructions(summary["id"])

    assert text.startswith("# Literature review")
    assert len(text) > 250_000
    assert index.get(summary["id"])._body is not None


def test_head_parsing_does_not_need_the_whole_file(scratch: Path) -> None:
    root = _write(scratch, GOOD, name="head")
    size = (root / "SKILL.md").stat().st_size

    assert size < HEAD_BYTES  # front matter fits in the head window
    assert load_skill(root).manifest.name == "Literature Review"


@pytest.mark.parametrize(
    "payload",
    [
        "name: x\ndescription: !!python/object/apply:os.system ['echo hi']\nversion: 1.0.0",
        "name: &a x\ndescription: y\nversion: 1.0.0",
        "name: *a\ndescription: y\nversion: 1.0.0",
        "name: x\ndescription: y\nversion: 1.0.0\nunknown: 1",
        "name: x\nname: y\ndescription: y\nversion: 1.0.0",
        "name: x\ndescription: y",
        "name: x\ndescription: y\nversion: 1.0.0\nscripts: [a, b]",
        "name: x\ndescription: y\nversion: 1.0.0\nnested:\n  deep: 1",
        "name: x\ndescription: y\nversion: not-a-version",
        "name: x\ndescription: y\nversion: 1.0.0\nscripts:\n  - ../escape.py",
        "name: x\ndescription: y\nversion: 1.0.0\nkind: plugin",
        "name: x\tdescription: y\nversion: 1.0.0",
    ],
)
def test_hostile_manifests_are_rejected(payload: str) -> None:
    text = f"---\n{payload}\n---\nbody\n"

    with pytest.raises(SkillError):
        load_skill_text(text)


def load_skill_text(text: str) -> None:
    """Front matter plus manifest validation, exactly as ``load_skill`` does it."""
    data, _ = parse_front_matter(text)
    build_manifest(data)


def test_missing_front_matter_and_duplicate_blocks_are_rejected() -> None:
    with pytest.raises(SkillError):
        parse_front_matter("# just markdown\n")
    with pytest.raises(SkillError):
        parse_front_matter("---\nname: x\ndescription: y\nversion: 1.0.0\n---\nbody\n---\nagain\n")


def test_directory_hygiene_is_enforced(scratch: Path) -> None:
    root = _write(scratch, GOOD, name="link")
    outside = scratch / "outside.txt"
    outside.write_text("secret\n", encoding="utf-8")
    try:
        (root / "references" / "escape.txt").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available for this account")

    with pytest.raises(SkillError):
        load_skill(root)


def test_oversized_body_is_refused(scratch: Path) -> None:
    huge = "# " + "x" * (MAX_BODY_BYTES + 1024)
    root = _write(scratch, GOOD + huge, name="huge")
    document = load_skill(root)

    with pytest.raises(SkillError):
        document.instructions()


def test_index_skips_directories_without_a_manifest(scratch: Path) -> None:
    _write(scratch, GOOD, name="kept")
    (scratch / "no-manifest").mkdir()
    (scratch / "no-manifest" / "notes.md").write_text("x\n", encoding="utf-8")
    index = SkillIndex(scratch).scan()

    assert [item["name"] for item in index.summaries()] == ["Literature Review"]
    assert index.errors == []


def test_index_records_broken_skills_instead_of_crashing(scratch: Path) -> None:
    _write(scratch, GOOD, name="kept")
    broken = scratch / "broken"
    broken.mkdir()
    (broken / "SKILL.md").write_text("---\nname: x\n---\nbody\n", encoding="utf-8")

    index = SkillIndex(scratch).scan()

    assert len(index) == 1
    assert index.errors and index.errors[0]["dir"] == "broken"
    assert "SkillError" in index.errors[0]["error"]
