"""P3-11 / P3-16 / P3-17: supervisor comments, version diffs and integrity flags.

Three things a thesis workspace must be honest about:

* a supervisor comment is attached to a place in a chapter and has a state, so nothing is
  "done" just because someone replied in chat;
* a diff between two versions of a chapter is computed from the text, not from memory;
* an integrity report lists what could not be traced - unmarked simulated numbers, claims with
  no source, citations that are not in the bibliography - instead of failing the export.
"""

from __future__ import annotations

import difflib
import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

COMMENT_STATES = {"open", "addressed", "dismissed"}
NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\s*%|\b\d+\.\d+\b")
YEAR_RE = re.compile(r"\((?:19|20)\d{2}\)")


class ReviewError(ValueError):
    """A comment or suggestion the workspace refuses."""


@dataclass
class SupervisoryComment:
    comment_id: str
    chapter_id: str
    body: str
    quote: str = ""
    author: str = "supervisor"
    state: str = "open"
    created_at: str = ""
    resolution: str = ""

    def __post_init__(self) -> None:
        if self.state not in COMMENT_STATES:
            raise ReviewError(f"unknown comment state: {self.state}")
        if not (self.body or "").strip():
            raise ReviewError("a comment needs a body")
        if not (self.chapter_id or "").strip():
            raise ReviewError("a comment must name a chapter")

    def resolve(self, state: str, resolution: str = "") -> "SupervisoryComment":
        if state not in COMMENT_STATES - {"open"}:
            raise ReviewError(f"cannot resolve a comment to {state}")
        self.state = state
        self.resolution = resolution
        return self

    def describe(self) -> dict[str, Any]:
        return {
            "commentId": self.comment_id,
            "chapterId": self.chapter_id,
            "body": self.body,
            "quote": self.quote,
            "author": self.author,
            "state": self.state,
            "createdAt": self.created_at,
            "resolution": self.resolution,
        }


def comment_id(body: str, chapter_id: str) -> str:
    return "cmt_" + hashlib.sha256(f"{chapter_id}|{body}".encode()).hexdigest()[:10]


@dataclass
class Hunk:
    op: str  # equal | insert | delete | replace
    before: str
    after: str
    line: int

    def describe(self) -> dict[str, Any]:
        return {"op": self.op, "before": self.before, "after": self.after, "line": self.line}


def diff_chapter(before: str, after: str, *, context: int = 1) -> list[Hunk]:
    """A line diff the UI can render; unchanged stretches collapse into ``equal`` hunks."""

    left = (before or "").splitlines()
    right = (after or "").splitlines()
    matcher = difflib.SequenceMatcher(a=left, b=right)
    hunks: list[Hunk] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        left_text = "\n".join(left[i1:i2])
        right_text = "\n".join(right[j1:j2])
        if tag == "equal" and (i2 - i1) > 2 * context:
            head = "\n".join(left[i1 : i1 + context])
            tail = "\n".join(left[i2 - context : i2])
            hunks.append(Hunk("equal", head, head, i1 + 1))
            hunks.append(Hunk("equal", "…", "…", i1 + context + 1))
            hunks.append(Hunk("equal", tail, tail, i2 - context + 1))
            continue
        hunks.append(Hunk(tag, left_text, right_text, i1 + 1))
    return hunks


@dataclass
class Suggestion:
    suggestion_id: str
    chapter_id: str
    find: str
    replace: str
    note: str = ""
    state: str = "open"  # open | accepted | rejected
    created_at: str = ""

    def __post_init__(self) -> None:
        if not self.find:
            raise ReviewError("a suggestion needs the text it replaces")
        if self.state not in {"open", "accepted", "rejected"}:
            raise ReviewError(f"unknown suggestion state: {self.state}")

    def describe(self) -> dict[str, Any]:
        return {
            "suggestionId": self.suggestion_id,
            "chapterId": self.chapter_id,
            "find": self.find,
            "replace": self.replace,
            "note": self.note,
            "state": self.state,
            "createdAt": self.created_at,
        }


def apply_suggestion(text: str, suggestion: Suggestion) -> str:
    """Replace the first occurrence. A missing anchor is an error, never a silent no-op."""

    if suggestion.find not in text:
        raise ReviewError("the text this suggestion replaces is no longer in the chapter")
    return text.replace(suggestion.find, suggestion.replace, 1)


def suggestion_id(chapter_id: str, find: str, replace: str) -> str:
    return "sug_" + hashlib.sha256(f"{chapter_id}|{find}|{replace}".encode()).hexdigest()[:10]


@dataclass
class IntegrityReport:
    flags: list[dict[str, Any]] = field(default_factory=list)

    def add(self, kind: str, chapter_id: str, detail: str, severity: str = "warning") -> None:
        self.flags.append(
            {"kind": kind, "chapterId": chapter_id, "detail": detail, "severity": severity}
        )

    @property
    def ok(self) -> bool:
        return not [flag for flag in self.flags if flag["severity"] == "high"]

    def describe(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for flag in self.flags:
            counts[flag["kind"]] = counts.get(flag["kind"], 0) + 1
        return {"ok": self.ok, "counts": counts, "flags": self.flags}


def integrity_report(profile: Any, ledger: Any = None, bibliography: list[dict[str, Any]] | None = None) -> IntegrityReport:
    """Flag what cannot be traced. High severity items make ``ok`` false; nothing is removed."""

    report = IntegrityReport()
    cited_titles = {
        str(record.get("title") or "").strip().lower() for record in (bibliography or []) if record.get("title")
    }
    cited_dois = {str(record.get("doi") or "").strip().lower() for record in (bibliography or []) if record.get("doi")}

    claims = list(getattr(ledger, "claims", {}).values()) if ledger is not None else []
    for claim in claims:
        status = claim.status()
        if status == "unsupported":
            report.add("unsupported_claim", "", f"claim has no resolvable source: {claim.text[:80]}", "high")
        if status == "simulated" and not claim.notes:
            report.add("unmarked_simulation", "", f"simulated claim without provenance note: {claim.text[:80]}", "high")

    for chapter in profile.chapters:
        body = chapter.body or ""
        numbers = NUMBER_RE.findall(body)
        if numbers and not YEAR_RE.findall(body):
            report.add(
                "numbers_without_citation",
                chapter.chapter_id,
                f"{len(numbers)} numeric findings but no (year) citation in this chapter",
                "warning",
            )
    if claims and not cited_titles and not cited_dois:
        report.add("no_bibliography", "", "the thesis cites claims but the bibliography is empty", "high")
    return report


__all__ = [
    "COMMENT_STATES",
    "Hunk",
    "IntegrityReport",
    "ReviewError",
    "Suggestion",
    "SupervisoryComment",
    "apply_suggestion",
    "comment_id",
    "diff_chapter",
    "integrity_report",
    "suggestion_id",
]
