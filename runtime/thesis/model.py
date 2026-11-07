"""P3-01: thesis projects, degree levels and school templates.

A thesis project is a *project* with a thesis profile attached: a degree level (undergraduate or
postgraduate), a discipline and a school template. The template is a reference, not a copy: the
DOCX that the school publishes stays in the project workspace and the profile only records which
file it is plus the style keys we managed to parse from it (P3-12).

Everything here is plain data plus validation; persistence lives in ``runtime.sidecar.store``
(``thesis_chapters`` and ``thesis_versions`` tables, added in schema v5).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

DEGREE_LEVELS = {"undergraduate": "本科", "postgraduate": "硕士"}
PROJECT_ID_RE = re.compile(r"^prj_[A-Za-z0-9]{4,32}$")
CHAPTER_ID_RE = re.compile(r"^ch_[a-z0-9_]{2,40}$")
MAX_CHAPTERS = 60
MAX_BODY_CHARS = 400_000

# The canonical chapter skeleton each degree level starts from. Schools vary, but every thesis
# has these parts; the template step (P3-12) only changes styling and numbering, not the skeleton.
SKELETONS: dict[str, list[tuple[str, str]]] = {
    "undergraduate": [
        ("ch_abstract", "摘要"),
        ("ch_abstract_en", "Abstract"),
        ("ch_intro", "第一章 绪论"),
        ("ch_related", "第二章 相关技术"),
        ("ch_design", "第三章 系统设计"),
        ("ch_impl", "第四章 系统实现"),
        ("ch_test", "第五章 测试与结果"),
        ("ch_conclusion", "第六章 总结与展望"),
        ("ch_refs", "参考文献"),
        ("ch_ack", "致谢"),
    ],
    "postgraduate": [
        ("ch_abstract", "摘要"),
        ("ch_abstract_en", "Abstract"),
        ("ch_intro", "第一章 绪论"),
        ("ch_survey", "第二章 文献综述"),
        ("ch_method", "第三章 研究方法"),
        ("ch_experiment", "第四章 实验与结果"),
        ("ch_discussion", "第五章 讨论"),
        ("ch_conclusion", "第六章 结论"),
        ("ch_refs", "参考文献"),
        ("ch_appendix", "附录"),
        ("ch_ack", "致谢"),
    ],
}


class ThesisError(ValueError):
    """A thesis profile or chapter that the runtime refuses."""


@dataclass
class SchoolTemplate:
    """A DOCX template uploaded by the user, kept in their own project workspace."""

    path: str
    sha256: str
    style_keys: dict[str, Any] = field(default_factory=dict)
    parsed_at: str = ""

    def describe(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "sha256": self.sha256,
            "styleKeys": sorted(self.style_keys),
            "parsedAt": self.parsed_at,
        }


@dataclass
class Chapter:
    chapter_id: str
    title: str
    body: str = ""
    order_index: int = 0
    version: int = 0

    def describe(self) -> dict[str, Any]:
        return {
            "id": self.chapter_id,
            "title": self.title,
            "orderIndex": self.order_index,
            "version": self.version,
            "chars": len(self.body),
        }


@dataclass
class ThesisProfile:
    project_id: str
    title: str
    degree: str = "undergraduate"
    discipline: str = ""
    school: str = ""
    language: str = "zh"
    template: SchoolTemplate | None = None
    chapters: list[Chapter] = field(default_factory=list)

    # ------------------------------------------------------------------ validation

    @classmethod
    def create(
        cls,
        project_id: str,
        title: str,
        *,
        degree: str = "undergraduate",
        discipline: str = "",
        school: str = "",
    ) -> "ThesisProfile":
        if not PROJECT_ID_RE.match(project_id):
            raise ThesisError("project id must look like prj_<alnum>")
        title = title.strip()
        if not title:
            raise ThesisError("a thesis needs a title")
        if degree not in DEGREE_LEVELS:
            raise ThesisError(f"degree must be one of {sorted(DEGREE_LEVELS)}")
        profile = cls(
            project_id=project_id,
            title=title,
            degree=degree,
            discipline=discipline.strip(),
            school=school.strip(),
        )
        profile.apply_skeleton()
        return profile

    def apply_skeleton(self) -> None:
        skeleton = SKELETONS[self.degree]
        self.chapters = [
            Chapter(chapter_id=chapter_id, title=title, order_index=index)
            for index, (chapter_id, title) in enumerate(skeleton)
        ]

    def switch_degree(self, degree: str) -> dict[str, Any]:
        """Switching level keeps the text of every chapter that exists in both skeletons.

        Nothing is deleted silently: chapters that disappear from the new skeleton are returned
        so the caller can archive them, and the caller decides.
        """

        if degree not in DEGREE_LEVELS:
            raise ThesisError(f"degree must be one of {sorted(DEGREE_LEVELS)}")
        previous = {chapter.chapter_id: chapter for chapter in self.chapters}
        self.degree = degree
        self.apply_skeleton()
        kept, dropped = [], []
        for chapter in self.chapters:
            old = previous.get(chapter.chapter_id)
            if old is not None:
                chapter.body = old.body
                chapter.version = old.version
                kept.append(chapter.chapter_id)
        new_ids = {chapter.chapter_id for chapter in self.chapters}
        dropped = [chapter_id for chapter_id in previous if chapter_id not in new_ids]
        return {"degree": degree, "kept": kept, "dropped": dropped, "chapters": len(self.chapters)}

    # --------------------------------------------------------------------- chapters

    def chapter(self, chapter_id: str) -> Chapter:
        for chapter in self.chapters:
            if chapter.chapter_id == chapter_id:
                return chapter
        raise ThesisError(f"unknown chapter: {chapter_id}")

    def update_chapter(self, chapter_id: str, body: str) -> Chapter:
        if len(body) > MAX_BODY_CHARS:
            raise ThesisError(f"a chapter body is limited to {MAX_BODY_CHARS} characters")
        chapter = self.chapter(chapter_id)
        chapter.body = body
        chapter.version += 1
        return chapter

    def degree_label(self) -> str:
        """The human label for the degree level, used on the title page."""

        return DEGREE_LEVELS.get(self.degree, self.degree)

    def word_count(self) -> dict[str, int]:
        counts = {chapter.chapter_id: len(chapter.body) for chapter in self.chapters}
        return {"total": sum(counts.values()), **counts}

    # ------------------------------------------------------------------ persistence

    def to_record(self) -> dict[str, Any]:
        return {
            "projectId": self.project_id,
            "title": self.title,
            "degree": self.degree,
            "discipline": self.discipline,
            "school": self.school,
            "language": self.language,
            "template": self.template.describe() if self.template else None,
        }

    def describe(self) -> dict[str, Any]:
        return {
            **self.to_record(),
            "degreeLabel": DEGREE_LEVELS[self.degree],
            "chapters": [chapter.describe() for chapter in self.chapters],
            "words": self.word_count()["total"],
        }

    @classmethod
    def from_record(cls, record: dict[str, Any], chapters: list[dict[str, Any]] | None = None) -> "ThesisProfile":
        template = record.get("template")
        profile = cls(
            project_id=str(record["projectId"]),
            title=str(record["title"]),
            degree=str(record.get("degree") or "undergraduate"),
            discipline=str(record.get("discipline") or ""),
            school=str(record.get("school") or ""),
            language=str(record.get("language") or "zh"),
            template=SchoolTemplate(
                path=str(template["path"]),
                sha256=str(template["sha256"]),
                style_keys=dict(template.get("styleKeys") or {}),
                parsed_at=str(template.get("parsedAt") or ""),
            )
            if template
            else None,
        )
        profile.chapters = [
            Chapter(
                chapter_id=str(item["id"]),
                title=str(item["title"]),
                body=str(item.get("body") or ""),
                order_index=int(item.get("orderIndex") or 0),
                version=int(item.get("version") or 0),
            )
            for item in (chapters or [])
        ] or profile.chapters
        if not profile.chapters:
            profile.apply_skeleton()
        return profile


__all__ = [
    "CHAPTER_ID_RE",
    "DEGREE_LEVELS",
    "MAX_BODY_CHARS",
    "MAX_CHAPTERS",
    "SKELETONS",
    "Chapter",
    "SchoolTemplate",
    "ThesisError",
    "ThesisProfile",
]
