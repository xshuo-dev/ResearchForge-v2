"""P3-15: table of contents and cross references must agree with the document.

The rule this module enforces: a reference either resolves to a real numbered item or it is
reported as broken. Nothing is silently dropped, because a thesis with a dangling "如图 3 所示"
is a defect a reviewer will find later, at the worst moment.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

FIGURE_RE = re.compile(r"(?:图|figure)\s*([0-9]+(?:[-.][0-9]+)?)", re.IGNORECASE)
TABLE_RE = re.compile(r"(?:表|table)\s*([0-9]+(?:[-.][0-9]+)?)", re.IGNORECASE)
EQUATION_RE = re.compile(r"(?:式|equation|eq\.)\s*\(?\s*([0-9]+(?:[-.][0-9]+)?)", re.IGNORECASE)
LABEL_RE = re.compile(r"\\(?:ref|autoref)\{([^}]{1,64})\}")
# A caption is only a caption when it is written like one ("图 1: ..."). A prose line that
# happens to start with "图 7 尚未绘制" is a reference, and a reference to a missing figure
# must be reported rather than silently becoming the figure itself.
CAPTION_FIGURE = re.compile(r"^(?:图|figure)\s*([0-9]+(?:[-.][0-9]+)?)\s*[:：]\s*(.*)$", re.IGNORECASE)
CAPTION_TABLE = re.compile(r"^(?:表|table)\s*([0-9]+(?:[-.][0-9]+)?)\s*[:：]\s*(.*)$", re.IGNORECASE)
LABEL_DEF = re.compile(r"\\label\{([^}]{1,64})\}")


@dataclass
class NumberedItem:
    kind: str  # figure | table | equation | label
    number: str
    chapter: str
    caption: str = ""

    def describe(self) -> dict[str, Any]:
        return {"kind": self.kind, "number": self.number, "chapter": self.chapter, "caption": self.caption}


@dataclass
class ReferenceProblem:
    chapter: str
    kind: str
    target: str
    reason: str

    def describe(self) -> dict[str, Any]:
        return {"chapter": self.chapter, "kind": self.kind, "target": self.target, "reason": self.reason}


@dataclass
class NumberingReport:
    items: list[NumberedItem] = field(default_factory=list)
    problems: list[ReferenceProblem] = field(default_factory=list)
    toc: list[dict[str, Any]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems

    def describe(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "items": [item.describe() for item in self.items],
            "problems": [problem.describe() for problem in self.problems],
            "toc": self.toc,
        }


def collect(profile: Any) -> NumberingReport:
    """Walk the chapters once: collect captions/labels, then verify every reference."""

    report = NumberingReport()
    by_number: dict[tuple[str, str], NumberedItem] = {}
    labels: dict[str, NumberedItem] = {}

    for chapter in profile.chapters:
        for line in (chapter.body or "").splitlines():
            stripped = line.strip()
            figure = CAPTION_FIGURE.match(stripped)
            if figure:
                item = NumberedItem("figure", figure.group(1), chapter.chapter_id, figure.group(2).strip())
                by_number[("figure", item.number)] = item
                report.items.append(item)
                continue
            table = CAPTION_TABLE.match(stripped)
            if table:
                item = NumberedItem("table", table.group(1), chapter.chapter_id, table.group(2).strip())
                by_number[("table", item.number)] = item
                report.items.append(item)
            for label in LABEL_DEF.findall(stripped):
                item = NumberedItem("label", label, chapter.chapter_id, stripped[:80])
                labels[label] = item
                report.items.append(item)

    for chapter in profile.chapters:
        body = chapter.body or ""
        for match in FIGURE_RE.finditer(body):
            number = match.group(1)
            if ("figure", number) not in by_number:
                report.problems.append(
                    ReferenceProblem(chapter.chapter_id, "figure", number, "no figure carries this number")
                )
        for match in TABLE_RE.finditer(body):
            number = match.group(1)
            if ("table", number) not in by_number:
                report.problems.append(
                    ReferenceProblem(chapter.chapter_id, "table", number, "no table carries this number")
                )
        for match in EQUATION_RE.finditer(body):
            number = match.group(1)
            if ("equation", number) not in by_number and not any(
                item.kind == "equation" and item.number == number for item in report.items
            ):
                report.problems.append(
                    ReferenceProblem(chapter.chapter_id, "equation", number, "no equation carries this number")
                )
        for label in LABEL_RE.findall(body):
            if label not in labels:
                report.problems.append(
                    ReferenceProblem(chapter.chapter_id, "label", label, "no \\label defines this key")
                )

    for index, chapter in enumerate(profile.chapters, start=1):
        report.toc.append(
            {
                "level": 1,
                "number": str(index),
                "title": chapter.title,
                "chapterId": chapter.chapter_id,
                "words": len((chapter.body or "").split()),
            }
        )
    return report


__all__ = ["NumberedItem", "NumberingReport", "ReferenceProblem", "collect"]
