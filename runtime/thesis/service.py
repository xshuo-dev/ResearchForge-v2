"""P3 service layer: the thesis workspace as the sidecar exposes it.

Everything here is storage + pure thesis logic; the HTTP layer stays a thin translator. The one
rule that matters for the gate: nothing is reported as "done" unless it really happened. A failed
export returns a fallback result with the real error, a literature search records its provenance,
and an unsupported claim keeps that status when it is listed back.
"""

from __future__ import annotations
import logging
import sys

import hashlib
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from runtime.thesis.bibliography import BibliographyError, Record, dump as dump_records, parse as parse_records
from runtime.thesis.docx import ExportResult, export as export_thesis, read_template
from runtime.thesis.evidence import Claim, EvidenceError, EvidenceLedger, Source
from runtime.thesis.literature import LiteratureError, dedup, verify_all
from runtime.thesis.model import ThesisError, ThesisProfile
from runtime.thesis.writing import ThesisWritingError
from runtime.thesis.numbering import collect as collect_numbering
from runtime.thesis.review import (
    ReviewError,
    SupervisoryComment,
    comment_id,
    diff_chapter,
    integrity_report,
)

KIND_WORK = "work"
KIND_RECORD = "record"
KIND_CLAIM = "claim"
KIND_COMMENT = "comment"
KIND_OUTLINE = "outline"
MAX_QUERY = 200



_log = logging.getLogger(__name__)
class ThesisServiceError(ValueError):
    """A request the thesis service refuses."""


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


class ThesisService:
    def __init__(self, store: Any, *, search_factory: Any = None, writer_factory: Any = None) -> None:
        self.store = store
        self._search_factory = search_factory
        self._writer_factory = writer_factory

    # ---------------------------------------------------------------- projects
    def create(
        self,
        project_id: str,
        title: str,
        *,
        degree: str = "undergraduate",
        discipline: str = "",
        school: str = "",
        language: str = "zh",
    ) -> dict[str, Any]:
        try:
            project = self.store.get_project(project_id)
        except Exception:  # noqa: BLE001 - the store signals "missing" with its own error type
            _log.debug("suppressed exception at %s:%d: %s", __name__, 68, sys.exc_info()[1])
            project = None
        if project is None:
            raise ThesisServiceError(f"unknown project: {project_id}")
        profile = ThesisProfile.create(project_id, title, degree=degree, discipline=discipline, school=school)
        self.store.save_thesis_project(
            {
                "project_id": project_id,
                "title": title,
                "degree": profile.degree,
                "discipline": discipline,
                "school": school,
                "language": language,
                "template": {},
            }
        )
        for order, chapter in enumerate(profile.chapters):
            self.store.save_thesis_chapter(
                project_id,
                {
                    "chapter_id": chapter.chapter_id,
                    "title": chapter.title,
                    "body": chapter.body,
                    "order_index": order,
                    "version": chapter.version,
                },
            )
        self.store.audit("thesis_create", {"projectId": project_id, "degree": profile.degree})
        return self.load(project_id)

    def load(self, project_id: str) -> dict[str, Any]:
        record = self.store.get_thesis_project(project_id)
        if record is None:
            raise ThesisServiceError(f"no thesis workspace for project {project_id}")
        profile = self._profile(record)
        return {
            "project": {
                "projectId": profile.project_id,
                "title": profile.title,
                "degree": profile.degree,
                "degreeLabel": profile.degree_label(),
                "discipline": profile.discipline,
                "school": profile.school,
                "language": profile.language,
                "template": record.get("template") or {},
                "updatedAt": record.get("updated_at"),
            },
            "chapters": [
                {
                    "chapterId": chapter.chapter_id,
                    "title": chapter.title,
                    "body": chapter.body,
                    "orderIndex": chapter.order_index,
                    "version": chapter.version,
                    "words": len(chapter.body.split()),
                }
                for chapter in profile.chapters
            ],
            "words": {"total": profile.word_count(), "chapters": len(profile.chapters)},
            "numbering": collect_numbering(profile).describe(),
            "integrity": integrity_report(profile, self.ledger(project_id), self.records(project_id)).describe(),
        }

    def _profile(self, record: dict[str, Any]) -> ThesisProfile:
        chapters = self.store.list_thesis_chapters(record["project_id"])
        if not chapters:
            raise ThesisServiceError("this thesis workspace has no chapters yet")
        return ThesisProfile.from_record(
            {
                "projectId": record["project_id"],
                "title": record["title"],
                "degree": record["degree"],
                "discipline": record.get("discipline") or "",
                "school": record.get("school") or "",
                "language": record.get("language") or "zh",
                # SchoolTemplate here is the spreadsheet-free variant: path/sha/styleKeys/parsedAt
                "template": {
                    "path": (record.get("template") or {}).get("path", ""),
                    "sha256": (record.get("template") or {}).get("sha256", ""),
                    "styleKeys": (record.get("template") or {}).get("headingStyles") or {},
                    "parsedAt": (record.get("template") or {}).get("parsedAt", ""),
                }
                if (record.get("template") or {}).get("path")
                else None,
            },
            [
                {
                    "id": row["chapter_id"],
                    "title": row["title"],
                    "body": row["body"],
                    "orderIndex": row["order_index"],
                    "version": row["version"],
                }
                for row in chapters
            ],
        )

    def update_chapter(self, project_id: str, chapter_id: str, body: str) -> dict[str, Any]:
        record = self.store.get_thesis_project(project_id)
        if record is None:
            raise ThesisServiceError(f"no thesis workspace for project {project_id}")
        profile = self._profile(record)
        try:
            chapter = profile.update_chapter(chapter_id, body)
        except ThesisError as error:
            raise ThesisServiceError(str(error)) from error
        saved = self.store.save_thesis_chapter(
            project_id,
            {
                "chapter_id": chapter.chapter_id,
                "title": chapter.title,
                "body": chapter.body,
                "order_index": chapter.order_index,
                "version": chapter.version,
            },
        )
        self.store.audit("thesis_chapter_saved", {"projectId": project_id, "chapterId": chapter_id, "version": chapter.version})
        return {
            "chapterId": saved["chapter_id"],
            "version": saved["version"],
            "numbering": collect_numbering(profile).describe(),
        }

    def set_template(self, project_id: str, path: str) -> dict[str, Any]:
        record = self.store.get_thesis_project(project_id)
        if record is None:
            raise ThesisServiceError(f"no thesis workspace for project {project_id}")
        try:
            template = read_template(Path(path))
        except ThesisError as error:
            raise ThesisServiceError(str(error)) from error
        self.store.save_thesis_project({**record, "template": template.describe()})
        self.store.audit("thesis_template_set", {"projectId": project_id, "sha256": template.sha256})
        return template.describe()

    def export(
        self,
        project_id: str,
        *,
        stem: str = "thesis",
        force_fallback: bool = False,
        format: str = "docx",
    ) -> dict[str, Any]:
        record = self.store.get_thesis_project(project_id)
        if record is None:
            raise ThesisServiceError(f"no thesis workspace for project {project_id}")
        project = self.store.get_project(project_id)
        if project is None:
            raise ThesisServiceError(f"unknown project: {project_id}")
        profile = self._profile(record)
        out_dir = Path(project["root"]) / "thesis"
        fmt = (format or "docx").strip().lower()
        if fmt not in {"docx", "pdf"}:
            raise ThesisServiceError(f"unsupported export format: {fmt}")
        template = None
        raw_template = record.get("template") or {}
        if raw_template.get("path"):
            try:
                template = read_template(Path(raw_template["path"]))
            except ThesisError:
                template = None
        bibliography = [
            item["body"] for item in self.store.list_thesis_documents(project_id, KIND_RECORD)
        ]
        if fmt == "pdf":
            try:
                from runtime.thesis.pdf_export import PdfExportError, export_pdf

                result: ExportResult = export_pdf(
                    profile, out_dir, bibliography=bibliography, stem=stem
                )
            except PdfExportError as error:
                raise ThesisServiceError(str(error)) from error
        else:
            result = export_thesis(
                profile,
                out_dir,
                bibliography=bibliography,
                evidence={"claims": [claim.describe() for claim in self.ledger(project_id).claims.values()]},
                template=template,
                stem=stem,
                force_fallback=force_fallback,
            )
        path = Path(result.path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""
        self.store.audit(
            "thesis_export",
            {"projectId": project_id, "format": result.format, "fallback": result.fallback, "sha256": digest},
        )
        payload = result.describe()
        payload["sha256OnDisk"] = digest
        payload["projectId"] = project_id
        return payload

    # ---------------------------------------------------------------- literature
    def _provider(self, name: str) -> Any:
        if self._search_factory is not None:
            return self._search_factory(name)
        from runtime.thesis.literature import Arxiv, Crossref, OpenAlex, SemanticScholar

        table = {"crossref": Crossref, "openalex": OpenAlex, "semantic_scholar": SemanticScholar, "arxiv": Arxiv}
        if name not in table:
            raise ThesisServiceError(f"unknown provider: {name}")
        return table[name]()

    def search(self, project_id: str, query: str, *, provider: str = "crossref", limit: int = 5) -> dict[str, Any]:
        query = (query or "").strip()
        if not query:
            raise ThesisServiceError("a literature search needs a query")
        if len(query) > MAX_QUERY:
            raise ThesisServiceError(f"the query is longer than {MAX_QUERY} characters")
        handle = self._provider(provider)
        try:
            works = handle.search(query, limit=limit)
        except LiteratureError as error:
            raise ThesisServiceError(str(error)) from error
        merged = dedup(works)
        for work in merged["unique"]:
            self.store.save_thesis_document(project_id, KIND_WORK, work.key, work.describe())
        self.store.audit("thesis_search", {"projectId": project_id, "provider": provider, "query": query, "hits": len(merged["unique"])})
        return {
            "provider": provider,
            "query": query,
            "works": [work.describe() for work in merged["unique"]],
            "dedup": {key: value for key, value in merged.items() if key != "unique"},
        }

    def verify(self, project_id: str, keys: list[str], *, provider: str = "crossref") -> dict[str, Any]:
        stored = {item["doc_id"]: item["body"] for item in self.store.list_thesis_documents(project_id, KIND_WORK)}
        selected = [stored[key] for key in keys if key in stored]
        if not selected:
            raise ThesisServiceError("none of those works are stored for this project")
        from runtime.thesis.literature import Work

        works = [Work.from_dict(item) for item in selected]
        handle = self._provider(provider)
        try:
            updated = verify_all(works, handle)
        except LiteratureError as error:
            raise ThesisServiceError(str(error)) from error
        for work in updated:
            self.store.save_thesis_document(project_id, KIND_WORK, work.key, work.describe())
        self.store.audit("thesis_verify", {"projectId": project_id, "provider": provider, "count": len(updated)})
        return {"provider": provider, "works": [work.describe() for work in updated]}

    # ---------------------------------------------------------------- bibliography
    def import_records(self, project_id: str, text: str, fmt: str = "bibtex") -> dict[str, Any]:
        try:
            records = parse_records(text, fmt)
        except BibliographyError as error:
            raise ThesisServiceError(str(error)) from error
        for record in records:
            key = (record.key or record.doi or hashlib.sha256(record.title.encode()).hexdigest()[:12]).lower()
            self.store.save_thesis_document(project_id, KIND_RECORD, key, asdict(record))
        self.store.audit("thesis_records_import", {"projectId": project_id, "format": fmt, "count": len(records)})
        return {"imported": len(records), "format": fmt}

    def records(self, project_id: str) -> list[dict[str, Any]]:
        return [item["body"] for item in self.store.list_thesis_documents(project_id, KIND_RECORD)]

    def export_records(self, project_id: str, fmt: str = "bibtex") -> str:
        records = [Record(**{**item, "extra": item.get("extra") or {}}) for item in self.records(project_id)]
        try:
            return dump_records(records, fmt)
        except BibliographyError as error:
            raise ThesisServiceError(str(error)) from error

    # ---------------------------------------------------------------- evidence
    def ledger(self, project_id: str) -> EvidenceLedger:
        ledger = EvidenceLedger()
        for item in self.store.list_thesis_documents(project_id, KIND_CLAIM):
            body = item["body"]
            ledger.add(
                Claim(
                    claim_id=str(body.get("claimId") or item["doc_id"]),
                    text=str(body.get("text") or ""),
                    kind=str(body.get("kind") or "statement"),
                    sources=[
                        Source(
                            source_id=str(source.get("sourceId") or ""),
                            kind=str(source.get("kind") or "pdf"),
                            locator=str(source.get("locator") or ""),
                            title=str(source.get("title") or ""),
                            page=source.get("page"),
                            quote=str(source.get("quote") or ""),
                            sha256=str(source.get("sha256") or ""),
                        )
                        for source in body.get("sources") or []
                    ],
                    experiment=body.get("experiment"),
                    simulated=bool(body.get("simulated")),
                    notes=list(body.get("notes") or []),
                )
            )
        return ledger

    def add_claim(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        text = str(payload.get("text") or "").strip()
        if not text:
            raise ThesisServiceError("a claim needs text")
        claim_id = str(payload.get("claimId") or ("clm_" + hashlib.sha256(text.encode()).hexdigest()[:10]))
        try:
            claim = Claim(
                claim_id=claim_id,
                text=text,
                kind=str(payload.get("kind") or "statement"),
                sources=[
                    Source(
                        source_id=str(source.get("sourceId") or ""),
                        kind=str(source.get("kind") or "web"),
                        locator=str(source.get("locator") or ""),
                        title=str(source.get("title") or ""),
                        page=source.get("page"),
                        quote=str(source.get("quote") or ""),
                        sha256=str(source.get("sha256") or ""),
                    )
                    for source in payload.get("sources") or []
                ],
                experiment=payload.get("experiment"),
                simulated=bool(payload.get("simulated")),
                notes=list(payload.get("notes") or []),
            )
        except EvidenceError as error:
            raise ThesisServiceError(str(error)) from error
        described = claim.describe()
        self.store.save_thesis_document(project_id, KIND_CLAIM, claim.claim_id, described)
        self.store.audit("thesis_claim_added", {"projectId": project_id, "claimId": claim.claim_id, "status": described["status"]})
        return described

    def claims(self, project_id: str) -> dict[str, Any]:
        ledger = self.ledger(project_id)
        return {
            "claims": [claim.describe() for claim in ledger.claims.values()],
            "summary": ledger.summary(),
        }

    # ---------------------------------------------------------------- review
    def comments(self, project_id: str) -> list[dict[str, Any]]:
        return [item["body"] for item in self.store.list_thesis_documents(project_id, KIND_COMMENT)]

    def add_comment(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = str(payload.get("body") or "").strip()
        chapter_id = str(payload.get("chapterId") or "").strip()
        try:
            comment = SupervisoryComment(
                comment_id=str(payload.get("commentId") or comment_id(body, chapter_id)),
                chapter_id=chapter_id,
                body=body,
                quote=str(payload.get("quote") or ""),
                author=str(payload.get("author") or "supervisor"),
                created_at=_now(),
            )
        except ReviewError as error:
            raise ThesisServiceError(str(error)) from error
        described = comment.describe()
        self.store.save_thesis_document(project_id, KIND_COMMENT, comment.comment_id, described)
        self.store.audit("thesis_comment_added", {"projectId": project_id, "commentId": comment.comment_id})
        return described

    def resolve_comment(self, project_id: str, comment_id_value: str, state: str, resolution: str = "") -> dict[str, Any]:
        stored = {item["doc_id"]: item["body"] for item in self.store.list_thesis_documents(project_id, KIND_COMMENT)}
        if comment_id_value not in stored:
            raise ThesisServiceError(f"unknown comment: {comment_id_value}")
        body = stored[comment_id_value]
        try:
            comment = SupervisoryComment(
                comment_id=body["commentId"],
                chapter_id=body["chapterId"],
                body=body["body"],
                quote=body.get("quote") or "",
                author=body.get("author") or "supervisor",
                state=body.get("state") or "open",
                created_at=body.get("createdAt") or "",
                resolution=body.get("resolution") or "",
            ).resolve(state, resolution)
        except ReviewError as error:
            raise ThesisServiceError(str(error)) from error
        described = comment.describe()
        self.store.save_thesis_document(project_id, KIND_COMMENT, comment.comment_id, described)
        return described

    def diff(self, project_id: str, chapter_id: str, before: str) -> dict[str, Any]:
        record = self.store.get_thesis_project(project_id)
        if record is None:
            raise ThesisServiceError(f"no thesis workspace for project {project_id}")
        profile = self._profile(record)
        chapter = profile.chapter(chapter_id)
        return {"hunks": [hunk.describe() for hunk in diff_chapter(before or "", chapter.body)]}

    # ---------------------------------------------------------------- AI writing (F6)
    # The thesis studio reuses the shared DeepSeek provider (runtime.llm_provider)
    # through ThesisWriter. Nothing here is a second model client; a missing key or
    # a failed call raises ThesisServiceError with the real reason instead of
    # falling back to a static template or a simulated response.

    def _writer(self) -> "ThesisWriter":
        if self._writer_factory is not None:
            return self._writer_factory()
        from runtime.thesis.writing import ThesisWriter

        return ThesisWriter()

    def _references(self, project_id: str, limit: int = 8) -> list[str]:
        """Format the project's stored works as numbered reference lines for a prompt."""

        works = [item["body"] for item in self.store.list_thesis_documents(project_id, KIND_WORK)]
        lines: list[str] = []
        for index, work in enumerate(works[:limit], start=1):
            authors = ", ".join(work.get("authors") or []) or "佚名"
            year = work.get("year") or ""
            title = work.get("title") or ""
            venue = work.get("venue") or ""
            lines.append(f"[{index}] {authors} ({year}). {title}" + (f". {venue}." if venue else "."))
        return lines

    def outline(self, project_id: str, requirement: str) -> dict[str, Any]:
        record = self.store.get_thesis_project(project_id)
        if record is None:
            raise ThesisServiceError(f"no thesis workspace for project {project_id}")
        profile = self._profile(record)
        writer = self._writer()
        try:
            result = writer.outline(
                title=profile.title,
                degree_label=profile.degree_label(),
                discipline=profile.discipline,
                requirement=requirement or "",
                existing_chapters=[chapter.title for chapter in profile.chapters],
            )
        except ThesisWritingError as error:
            raise ThesisServiceError(str(error)) from error
        described = result.describe()
        described["projectId"] = project_id
        self.store.save_thesis_document(project_id, KIND_OUTLINE, "outline", described)
        self._record_writing_run(
            project_id,
            kind="outline",
            chapter_id="",
            mode="outline",
            described=described,
            saved=False,
        )
        self.store.audit("thesis_outline_generated", {"projectId": project_id, "model": described["model"]})
        return described

    def write_chapter(
        self,
        project_id: str,
        chapter_id: str,
        requirement: str,
        *,
        mode: str = "draft",
        instruction: str = "",
        use_literature: bool = False,
        save: bool = False,
    ) -> dict[str, Any]:
        """Generate chapter text with the model.

        ``save`` is the user-confirmation gate: the default ``False`` returns the
        generated text for preview without touching the stored chapter; only an
        explicit ``save=True`` overwrites the chapter body (and bumps its version).
        """

        record = self.store.get_thesis_project(project_id)
        if record is None:
            raise ThesisServiceError(f"no thesis workspace for project {project_id}")
        profile = self._profile(record)
        chapter = profile.chapter(chapter_id)
        references = self._references(project_id) if use_literature else []
        writer = self._writer()
        try:
            if mode == "rewrite":
                result = writer.rewrite(
                    chapter_title=chapter.title,
                    body=chapter.body,
                    instruction=instruction or requirement or "",
                    mode="rewrite",
                    language=profile.language,
                )
            elif mode == "expand":
                result = writer.rewrite(
                    chapter_title=chapter.title,
                    body=chapter.body,
                    instruction=instruction or requirement or "",
                    mode="expand",
                    language=profile.language,
                )
            elif mode == "polish":
                result = writer.rewrite(
                    chapter_title=chapter.title,
                    body=chapter.body,
                    instruction=instruction or requirement or "",
                    mode="polish",
                    language=profile.language,
                )
            else:
                result = writer.draft(
                    title=profile.title,
                    chapter_title=chapter.title,
                    requirement=requirement or "",
                    references=references,
                    language=profile.language,
                )
        except ThesisWritingError as error:
            raise ThesisServiceError(str(error)) from error
        described = result.describe()
        described["projectId"] = project_id
        described["chapterId"] = chapter_id
        described["mode"] = mode
        described["saved"] = False
        if save:
            self._append_chapter_version(
                project_id,
                chapter_id=chapter.chapter_id,
                version=chapter.version,
                title=chapter.title,
                body=chapter.body,
                created_by="before_ai_save",
            )
            saved = self.store.save_thesis_chapter(
                project_id,
                {
                    "chapter_id": chapter.chapter_id,
                    "title": chapter.title,
                    "body": result.text,
                    "order_index": chapter.order_index,
                    "version": chapter.version + 1,
                },
            )
            self._append_chapter_version(
                project_id,
                chapter_id=chapter.chapter_id,
                version=int(saved["version"]),
                title=chapter.title,
                body=result.text,
                created_by=f"ai:{mode}",
            )
            described["saved"] = True
            described["version"] = saved["version"]
            self.store.audit(
                "thesis_chapter_ai_saved",
                {"projectId": project_id, "chapterId": chapter_id, "mode": mode, "model": described["model"]},
            )
        self._record_writing_run(
            project_id,
            kind="chapter",
            chapter_id=chapter_id,
            mode=mode,
            described=described,
            saved=bool(save),
        )
        return described

    # --------------------------------------------------- writing history (RC17)
    def _append_chapter_version(
        self,
        project_id: str,
        *,
        chapter_id: str,
        version: int,
        title: str,
        body: str,
        created_by: str,
    ) -> dict[str, Any]:
        return self.store.add_thesis_chapter_version(
            project_id,
            "cv_" + hashlib.sha256(
                f"{chapter_id}|{version}|{body}".encode("utf-8")
            ).hexdigest()[:16] + "_" + hashlib.sha256(
                f"{project_id}|{chapter_id}|{version}|{body}|{created_by}".encode("utf-8")
            ).hexdigest()[:8],
            chapter_id=chapter_id,
            version=version,
            title=title,
            body=body,
            created_by=created_by,
        )

    def _record_writing_run(
        self,
        project_id: str,
        *,
        kind: str,
        chapter_id: str,
        mode: str,
        described: dict[str, Any],
        saved: bool,
    ) -> dict[str, Any]:
        return self.store.create_thesis_writing_run(
            project_id,
            "wr_" + hashlib.sha256(
                f"{project_id}|{chapter_id}|{kind}|{mode}|{described.get('text', '')}"
                f"|{described.get('elapsedMs', 0)}".encode("utf-8")
            ).hexdigest()[:16],
            chapter_id=chapter_id,
            kind=kind,
            mode=mode,
            model=str(described.get("model") or ""),
            provider=str(described.get("provider") or ""),
            prompt_tokens=int(described.get("promptTokens") or 0),
            completion_tokens=int(described.get("completionTokens") or 0),
            total_tokens=int(described.get("totalTokens") or 0),
            elapsed_ms=int(described.get("elapsedMs") or 0),
            saved=saved,
            output_text=str(described.get("text") or ""),
            created_by="thesis_writer",
        )

    def chapter_versions(self, project_id: str, chapter_id: str) -> list[dict[str, Any]]:
        if self.store.get_thesis_project(project_id) is None:
            raise ThesisServiceError(f"no thesis workspace for project {project_id}")
        return self.store.list_thesis_chapter_versions(project_id, chapter_id)

    def chapter_version(
        self, project_id: str, chapter_id: str, version_id: str
    ) -> dict[str, Any]:
        if self.store.get_thesis_project(project_id) is None:
            raise ThesisServiceError(f"no thesis workspace for project {project_id}")
        snapshot = self.store.get_thesis_chapter_version(project_id, version_id)
        if snapshot["chapter_id"] != chapter_id:
            raise ThesisServiceError(
                f"version {version_id} belongs to chapter {snapshot['chapter_id']}"
            )
        return snapshot

    def restore_chapter_version(
        self, project_id: str, chapter_id: str, version_id: str
    ) -> dict[str, Any]:
        """Restore an old version by appending it as a new version - history is never deleted."""
        record = self.store.get_thesis_project(project_id)
        if record is None:
            raise ThesisServiceError(f"no thesis workspace for project {project_id}")
        profile = self._profile(record)
        chapter = profile.chapter(chapter_id)
        snapshot = self.store.get_thesis_chapter_version(project_id, version_id)
        if snapshot["chapter_id"] != chapter_id:
            raise ThesisServiceError(
                f"version {version_id} belongs to chapter {snapshot['chapter_id']}"
            )
        self._append_chapter_version(
            project_id,
            chapter_id=chapter.chapter_id,
            version=chapter.version,
            title=chapter.title,
            body=chapter.body,
            created_by="before_restore",
        )
        saved = self.store.save_thesis_chapter(
            project_id,
            {
                "chapter_id": chapter.chapter_id,
                "title": snapshot.get("title") or chapter.title,
                "body": snapshot["body"],
                "order_index": chapter.order_index,
                "version": chapter.version + 1,
            },
        )
        self._append_chapter_version(
            project_id,
            chapter_id=chapter.chapter_id,
            version=int(saved["version"]),
            title=str(snapshot.get("title") or chapter.title),
            body=snapshot["body"],
            created_by=f"restore:{version_id}",
        )
        self.store.audit(
            "thesis_chapter_version_restored",
            {"projectId": project_id, "chapterId": chapter_id, "versionId": version_id},
        )
        return {
            "chapterId": chapter.chapter_id,
            "version": saved["version"],
            "restoredFrom": version_id,
            "body": saved["body"],
        }

    def writing_runs(
        self, project_id: str, *, chapter_id: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        if self.store.get_thesis_project(project_id) is None:
            raise ThesisServiceError(f"no thesis workspace for project {project_id}")
        return self.store.list_thesis_writing_runs(
            project_id, chapter_id=chapter_id, limit=limit
        )


__all__ = ["ThesisService", "ThesisServiceError"]
