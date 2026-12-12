"""P4.1: the eight research capabilities, registered against real executors.

Each capability is declared once, in full, in :mod:`runtime.research.registry`; this module binds
those declarations to the executors that already exist in the thesis / research layers. Nothing here
re-implements a stage of the research pipeline - it adapts calls into the existing services so the
product owns the research domain while the registry stays the single entry point.

Executors are deliberately defensive about their arguments: every one validates its project id
through the store before doing work, so a capability call can never reach a service with a project
that does not exist.
"""

from __future__ import annotations
import logging

import subprocess
import sys
import time
from functools import partial
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from runtime.research.registry import Capability, CapabilityError, CapabilityRegistry

MAX_STDOUT_TAIL = 8000
MAX_STDERR_TAIL = 4000



_log = logging.getLogger(__name__)
@dataclass
class Context:
    """The services a capability executor may need.

    Every field is optional so the registry can be built and described in isolation (and in
    tests) without a store or a graph.
    """

    store: Any = None
    graph: Any = None
    thesis: Any = None
    projects: Any = None
    runner: Any = None


def _require_project(ctx: Context, project_id: str) -> dict[str, Any]:
    """Resolve a project, or refuse the call before any service is reached."""

    if ctx.store is None:
        raise CapabilityError("the capability registry is not bound to a store")
    if not (project_id or "").strip():
        raise CapabilityError("project_id is required")
    try:
        return ctx.store.get_project(project_id)
    except Exception as error:  # StoreError for an unknown project  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
        _log.debug("suppressed exception at %s:%d: %s", __name__, 53, sys.exc_info()[1])
        raise CapabilityError(f"no project with id {project_id!r}: {error}") from error


def _document_format(path: Path) -> str:
    return path.suffix.lower()


def _parsed_document(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Parse PDF, DOCX or TXT into (meta, pages) with real extraction, never invented text.

    Each page record carries the text that was actually read, so a parse result stays mapped to
    the original document and evidence extraction is grounded in it.
    """

    kind = _document_format(path)
    if kind == ".pdf":
        from runtime.thesis.pdf_extractor import analyze_document

        analysis = analyze_document(path)
        pages = [
            {
                "pageNumber": page.page_number,
                "text": page.text,
                "sectionTitle": page.section_title,
                "printedPageNumber": page.printed_page_number,
                "scanned": page.scanned,
                "notes": list(page.notes),
            }
            for page in analysis.pages
        ]
        return analysis.meta.describe(), pages

    if kind == ".docx":
        return _parse_docx(path)

    if kind in {".txt", ".md", ".text"}:
        return _parse_text(path)

    raise CapabilityError(f"unsupported document format: {kind or '(none)'} (expected PDF, DOCX or TXT)")


def _parse_docx(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    try:
        from docx import Document  # type: ignore
    except ImportError as error:
        raise CapabilityError("python-docx is not installed, so a .docx cannot be parsed") from error
    document = Document(str(path))
    paragraphs = [p.text for p in document.paragraphs]
    body = "\n".join(paragraph for paragraph in paragraphs if paragraph.strip())
    return (
        {
            "title": paragraphs[0].strip() if paragraphs else "",
            "author": "",
            "subject": "",
            "creator": "",
            "producer": "python-docx",
            "creationDate": "",
            "modificationDate": "",
            "pages": 1,
            "sha256": _digest(path),
            "bytes": path.stat().st_size,
            "format": "docx",
            "paragraphs": len(paragraphs),
        },
        [
            {
                "pageNumber": 1,
                "text": body,
                "sectionTitle": "Body",
                "printedPageNumber": None,
                "scanned": False,
                "notes": [],
            }
        ],
    )


def _parse_text(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    lines = [line.rstrip() for line in raw.splitlines()]
    first = next((line.strip() for line in lines if line.strip()), "")
    pages = [
        {
            "pageNumber": 1,
            "text": raw,
            "sectionTitle": "Body",
            "printedPageNumber": None,
            "scanned": False,
            "notes": [],
        }
    ]
    return (
        {
            "title": first,
            "author": "",
            "subject": "",
            "creator": "",
            "producer": "text",
            "creationDate": "",
            "modificationDate": "",
            "pages": 1,
            "sha256": _digest(path),
            "bytes": path.stat().st_size,
            "format": _document_format(path).lstrip("."),
            "lines": len(lines),
        },
        pages,
    )


def _digest(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()

def _project_dir(ctx: Context, project_id: str, subdir: str) -> Path:
    project = _require_project(ctx, project_id)
    base = Path(project.get("root") or ".")
    target = base / subdir
    target.mkdir(parents=True, exist_ok=True)
    return target


# --------------------------------------------------------------------- literature


def _literature_search(ctx: Context, *, project_id: str, query: str, provider: str = "crossref", limit: int = 5) -> dict[str, Any]:
    _require_project(ctx, project_id)
    if ctx.thesis is None:
        raise CapabilityError("literature_search needs a thesis service")
    return ctx.thesis.search(project_id, query, provider=provider, limit=int(limit))


def _literature_parse(ctx: Context, *, project_id: str, file_path: str) -> dict[str, Any]:
    _require_project(ctx, project_id)

    path = Path(file_path)
    if not path.is_file():
        raise CapabilityError(f"file does not exist: {file_path}")
    meta, pages = _parsed_document(path)
    return {
        "meta": meta,
        "pages": pages,
        "pageCount": len(pages),
        "scanned": any(page.get("scanned") for page in pages),
        "textAvailable": any((page.get("text") or "").strip() for page in pages),
    }


def _literature_summarize(ctx: Context, *, project_id: str, file_path: str, max_chars: int = 2000) -> dict[str, Any]:
    _require_project(ctx, project_id)

    path = Path(file_path)
    if not path.is_file():
        raise CapabilityError(f"file does not exist: {file_path}")
    meta, pages = _parsed_document(path)
    if not any((page.get("text") or "").strip() for page in pages):
        raise CapabilityError("this document has no extractable text; OCR is not enabled")
    body = "\n".join((page.get("text") or "") for page in pages if (page.get("text") or "").strip()).strip()
    section_titles = {(page.get("sectionTitle") or "").strip() for page in pages}
    return {
        "title": meta.get("title", ""),
        "author": meta.get("author", ""),
        "subject": meta.get("subject", ""),
        "creator": meta.get("creator", ""),
        "producer": meta.get("producer", ""),
        "format": meta.get("format", ""),
        "sections": sorted(title for title in section_titles if title),
        "charCount": len(body),
        "preview": body[: int(max_chars)],
    }


# --------------------------------------------------------------------- evidence


def _evidence_extraction(ctx: Context, *, project_id: str, file_path: str, page_number: int, text: str) -> dict[str, Any]:
    _require_project(ctx, project_id)
    if ctx.graph is None:
        raise CapabilityError("evidence_extraction needs an evidence graph")
    from runtime.thesis.pdf_extractor import PDFEvidenceExtractor, analyze_document

    path = Path(file_path)
    if not path.is_file():
        raise CapabilityError(f"file does not exist: {file_path}")
    if int(page_number) < 1:
        raise CapabilityError("page_number must be >= 1")
    analysis = analyze_document(path)
    extractor = PDFEvidenceExtractor(ctx.graph, project_id=project_id)
    return extractor.import_evidence(analysis, page_number=int(page_number), text=text, claim_id="")


# ------------------------------------------------------------------- verification


def _claim_verification(ctx: Context, *, project_id: str, claim_id: str, evidence_id: str) -> dict[str, Any]:
    _require_project(ctx, project_id)
    if ctx.graph is None:
        raise CapabilityError("claim_verification needs an evidence graph")
    from runtime.thesis.claim_verifier import ClaimVerificationService

    service = ClaimVerificationService(ctx.graph)
    outcome = dict(service.verify(project_id, claim_id, evidence_id, record=True))
    # the analyzer's verdict is a typed object; serialize it so the capability result is JSON-safe
    verdict = outcome.get("verdict")
    if hasattr(verdict, "to_record"):
        outcome["verdict"] = verdict.to_record()
    return outcome


def _citation_verification(
    ctx: Context,
    *,
    project_id: str,
    doi: str = "",
    title: str = "",
    authors: list[str] | None = None,
    year: int | None = None,
    venue: str = "",
) -> dict[str, Any]:
    _require_project(ctx, project_id)
    from runtime.thesis.literature import Crossref, OpenAlex, SemanticScholar
    from runtime.thesis.literature_verify import LiteratureVerifier

    verifier = LiteratureVerifier([Crossref(), OpenAlex(), SemanticScholar()])
    result = verifier.verify(doi=doi, title=title, authors=list(authors or []), year=year, venue=venue)
    described = result.describe()
    described["projectId"] = project_id
    described["notVerified"] = result.outcome == "unverified"
    return described


# --------------------------------------------------------------------- execution


def _python_analysis(ctx: Context, *, project_id: str, code: str, work_dir: str = "", timeout: float = 120.0) -> dict[str, Any]:
    _require_project(ctx, project_id)
    if not (code or "").strip():
        raise CapabilityError("code must not be empty")
    base = Path(work_dir) if work_dir else _project_dir(ctx, project_id, "analysis")
    started = time.monotonic()
    try:
        completed = subprocess.run(
            [sys.executable, "-I", "-c", code],
            cwd=str(base),
            capture_output=True,
            text=True,
            timeout=max(1.0, float(timeout)),
        )
    except subprocess.TimeoutExpired as error:
        return {
            "status": "timeout",
            "seconds": round(time.monotonic() - started, 3),
            "timeoutSeconds": timeout,
            "stdoutTail": (error.stdout or b"").decode("utf-8", "replace")[-MAX_STDOUT_TAIL:],
        }
    return {
        "status": "ok" if completed.returncode == 0 else "error",
        "exitCode": completed.returncode,
        "seconds": round(time.monotonic() - started, 3),
        "workDir": str(base),
        "stdoutTail": (completed.stdout or "")[-MAX_STDOUT_TAIL:],
        "stderrTail": (completed.stderr or "")[-MAX_STDERR_TAIL:],
    }


def _paper_generation(ctx: Context, *, project_id: str, requirement: str, chapter_id: str = "") -> dict[str, Any]:
    _require_project(ctx, project_id)
    if ctx.thesis is None:
        raise CapabilityError("paper_generation needs a thesis service")
    requirement = (requirement or "").strip()
    if not requirement:
        raise CapabilityError("a writing requirement is required")
    if chapter_id:
        return ctx.thesis.write_chapter(project_id, chapter_id, requirement, save=False)
    return ctx.thesis.outline(project_id, requirement)


# --------------------------------------------------------------------- declarations


def build_registry(ctx: Context) -> CapabilityRegistry:
    """Register all eight research capabilities against ``ctx`` and return the registry."""

    registry = CapabilityRegistry()

    def bind(executor):
        """Every executor takes the registry context first; the registry passes only call kwargs."""
        return partial(executor, ctx)

    registry.register(
        Capability(
            capability_id="literature_search",
            capability_name="文献检索",
            description="Query Crossref, OpenAlex, Semantic Scholar or arXiv for real bibliographic records, then deduplicate them.",
            input_schema={
                "type": "object",
                "required": ["projectId", "query"],
                "properties": {
                    "projectId": {"type": "string"},
                    "query": {"type": "string"},
                    "provider": {"type": "string", "enum": ["crossref", "openalex", "semantic_scholar", "arxiv"]},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                },
            },
            output_schema={"type": "object", "properties": {"works": {"type": "array"}, "dedup": {"type": "object"}}},
            provider="crossref+openalex+semantic_scholar+arxiv",
            execution_mode="network",
            timeout=60.0,
            retry_policy={"max_attempts": 2, "backoff_seconds": 2.0, "retry_on": ["SourceUnavailable"]},
            permission="research.literature.search",
            cost_policy={"cost_type": "network", "billable": False},
            validation_rules=["require:projectId", "require:query", "limit:limit=50"],
        ),
        bind(_literature_search),
    )

    registry.register(
        Capability(
            capability_id="literature_parse",
            capability_name="文献解析",
            description="Parse a PDF, DOCX or TXT document into title, author, sections, pages and text, keeping the mapping to the original.",
            input_schema={
                "type": "object",
                "required": ["projectId", "filePath"],
                "properties": {
                    "projectId": {"type": "string"},
                    "filePath": {"type": "string"},
                },
            },
            output_schema={"type": "object", "properties": {"meta": {"type": "object"}, "pages": {"type": "array"}}},
            provider="pypdf",
            execution_mode="deterministic",
            timeout=120.0,
            retry_policy={"max_attempts": 1, "backoff_seconds": 0},
            permission="research.literature.parse",
            cost_policy={"cost_type": "local", "billable": False},
            validation_rules=["require:projectId", "require:filePath"],
        ),
        bind(_literature_parse),
    )

    registry.register(
        Capability(
            capability_id="literature_summarize",
            capability_name="文献摘要",
            description="Summarize a document's title, author, sections and a bounded text preview.",
            input_schema={
                "type": "object",
                "required": ["projectId", "filePath"],
                "properties": {
                    "projectId": {"type": "string"},
                    "filePath": {"type": "string"},
                    "maxChars": {"type": "integer", "minimum": 200, "maximum": 8000},
                },
            },
            output_schema={"type": "object", "properties": {"title": {"type": "string"}, "sections": {"type": "array"}}},
            provider="pypdf",
            execution_mode="deterministic",
            timeout=120.0,
            retry_policy={"max_attempts": 1, "backoff_seconds": 0},
            permission="research.literature.read",
            cost_policy={"cost_type": "local", "billable": False},
            validation_rules=["require:projectId", "require:filePath"],
        ),
        bind(_literature_summarize),
    )

    registry.register(
        Capability(
            capability_id="evidence_extraction",
            capability_name="Evidence Extraction",
            description="Extract a grounded evidence fragment from a real page of a document into the evidence graph.",
            input_schema={
                "type": "object",
                "required": ["projectId", "filePath", "pageNumber", "text"],
                "properties": {
                    "projectId": {"type": "string"},
                    "filePath": {"type": "string"},
                    "pageNumber": {"type": "integer", "minimum": 1},
                    "text": {"type": "string"},
                },
            },
            output_schema={"type": "object", "properties": {"evidence": {"type": "object"}, "reused": {"type": "boolean"}}},
            provider="pypdf+evidence_graph",
            execution_mode="deterministic",
            timeout=120.0,
            retry_policy={"max_attempts": 1, "backoff_seconds": 0},
            permission="research.evidence.write",
            cost_policy={"cost_type": "local", "billable": False},
            validation_rules=["require:projectId", "require:filePath", "require:text"],
        ),
        bind(_evidence_extraction),
    )

    registry.register(
        Capability(
            capability_id="claim_verification",
            capability_name="Claim Verification",
            description="Judge whether evidence supports a claim and record the verdict in the evidence graph.",
            input_schema={
                "type": "object",
                "required": ["projectId", "claimId", "evidenceId"],
                "properties": {
                    "projectId": {"type": "string"},
                    "claimId": {"type": "string"},
                    "evidenceId": {"type": "string"},
                },
            },
            output_schema={"type": "object", "properties": {"verdict": {"type": "object"}, "record": {"type": "object"}}},
            provider="claim_verifier",
            execution_mode="deterministic",
            timeout=60.0,
            retry_policy={"max_attempts": 1, "backoff_seconds": 0},
            permission="research.claim.verify",
            cost_policy={"cost_type": "local", "billable": False},
            validation_rules=["require:projectId", "require:claimId", "require:evidenceId"],
        ),
        bind(_claim_verification),
    )

    registry.register(
        Capability(
            capability_id="citation_verification",
            capability_name="Citation Verification",
            description="Check a citation's DOI, title, authors, year and venue against the real open registries.",
            input_schema={
                "type": "object",
                "required": ["projectId", "doi", "title"],
                "properties": {
                    "projectId": {"type": "string"},
                    "doi": {"type": "string"},
                    "title": {"type": "string"},
                    "authors": {"type": "array", "items": {"type": "string"}},
                    "year": {"type": "integer"},
                    "venue": {"type": "string"},
                },
            },
            output_schema={"type": "object", "properties": {"outcome": {"type": "string"}, "providers": {"type": "array"}}},
            provider="crossref+openalex+semantic_scholar",
            execution_mode="network",
            timeout=90.0,
            retry_policy={"max_attempts": 2, "backoff_seconds": 3.0, "retry_on": ["SourceUnavailable"]},
            permission="research.citation.verify",
            cost_policy={"cost_type": "network", "billable": False},
            validation_rules=["require:projectId", "require:doi", "require:title"],
        ),
        bind(_citation_verification),
    )

    registry.register(
        Capability(
            capability_id="python_analysis",
            capability_name="Python 数据分析",
            description="Run a bounded Python analysis script in the project workspace with a hard timeout.",
            input_schema={
                "type": "object",
                "required": ["projectId", "code"],
                "properties": {
                    "projectId": {"type": "string"},
                    "code": {"type": "string"},
                    "workDir": {"type": "string"},
                    "timeout": {"type": "number", "minimum": 1, "maximum": 3600},
                },
            },
            output_schema={"type": "object", "properties": {"status": {"type": "string"}, "stdoutTail": {"type": "string"}}},
            provider="cpython",
            execution_mode="sandboxed",
            timeout=150.0,
            retry_policy={"max_attempts": 1, "backoff_seconds": 0},
            permission="research.python.execute",
            cost_policy={"cost_type": "local", "billable": False},
            validation_rules=["require:projectId", "require:code", "limit:timeout=3600"],
        ),
        bind(_python_analysis),
    )

    registry.register(
        Capability(
            capability_id="paper_generation",
            capability_name="论文生成",
            description="Generate a paper outline, or draft a chapter, from a writing requirement through the model writer.",
            input_schema={
                "type": "object",
                "required": ["projectId", "requirement"],
                "properties": {
                    "projectId": {"type": "string"},
                    "requirement": {"type": "string"},
                    "chapterId": {"type": "string"},
                },
            },
            output_schema={"type": "object", "properties": {"text": {"type": "string"}, "model": {"type": "string"}}},
            provider="thesis_writer",
            execution_mode="model",
            timeout=300.0,
            retry_policy={"max_attempts": 2, "backoff_seconds": 5.0, "retry_on": ["ModelCallError"]},
            permission="research.paper.write",
            cost_policy={"cost_type": "model", "billable": True, "input_price_per_1k": 0.0, "output_price_per_1k": 0.0},
            validation_rules=["require:projectId", "require:requirement"],
        ),
        bind(_paper_generation),
    )

    return registry


__all__ = ["Context", "build_registry"]
