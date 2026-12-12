"""RC9: Research Project Management.

Turns the RC1 conversation-workspace ``projects`` table into a long-lived **research project
container**. A research project owns its research plan (phases), its milestones, and (in later
RC9 sub-stages) its literature collection, evidence, revisions and progress. RC9 only
*organizes, aggregates and isolates*: it never re-implements the evidence verification of RC6 or
the paper revision of RC8 - those stay in their own modules and are surfaced here as project-level
views.

Core invariants:

* every project, phase and milestone is bound to a real ``project_id`` and persisted for real;
* project status follows an explicit state machine - illegal jumps are refused, not repaired;
* ``archived`` projects refuse further writes, so a closed project cannot silently change;
* nothing is reported as done unless a real record exists behind it.

The service is deterministic and offline-testable; no model call is involved.
"""

from __future__ import annotations
import logging
import sys

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any



_log = logging.getLogger(__name__)
def _normalize_doi(doi: str) -> str:
    """Lowercase a DOI and strip the common resolver prefix so matching is reliable."""

    text = (doi or "").strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi.org/", "doi:"):
        if text.startswith(prefix):
            text = text[len(prefix):]
            break
    return text.strip()


_WS = re.compile(r"\s+")


def _normalize_title(title: str) -> str:
    """Casefold + collapse whitespace + strip trailing punctuation for title dedup."""

    text = _WS.sub(" ", (title or "").strip()).casefold()
    return text.strip(" .,;:")

# ---- project lifecycle ------------------------------------------------------
PROJECT_ACTIVE = "active"
PROJECT_PAUSED = "paused"
PROJECT_COMPLETED = "completed"
PROJECT_ARCHIVED = "archived"
PROJECT_STATUSES = (PROJECT_ACTIVE, PROJECT_PAUSED, PROJECT_COMPLETED, PROJECT_ARCHIVED)

#: Legal project status transitions. ``archived`` may be reopened (preserving RC1's
#: un-archive behaviour) but a completed project may only be archived, never silently reopened.
_PROJECT_TRANSITIONS = {
    PROJECT_ACTIVE: {PROJECT_PAUSED, PROJECT_COMPLETED, PROJECT_ARCHIVED},
    PROJECT_PAUSED: {PROJECT_ACTIVE, PROJECT_COMPLETED, PROJECT_ARCHIVED},
    PROJECT_COMPLETED: {PROJECT_ARCHIVED},
    PROJECT_ARCHIVED: {PROJECT_ACTIVE},
}

# ---- phase / milestone status ----------------------------------------------
PHASE_PENDING = "pending"
PHASE_IN_PROGRESS = "in_progress"
PHASE_COMPLETED = "completed"
PHASE_STATUSES = (PHASE_PENDING, PHASE_IN_PROGRESS, PHASE_COMPLETED)

MILESTONE_PENDING = "pending"
MILESTONE_IN_PROGRESS = "in_progress"
MILESTONE_ACHIEVED = "achieved"
MILESTONE_SKIPPED = "skipped"
MILESTONE_STATUSES = (MILESTONE_PENDING, MILESTONE_IN_PROGRESS, MILESTONE_ACHIEVED, MILESTONE_SKIPPED)

#: RC12.5 project long-term memory kinds. Each is a real, project-scoped slice of
#: durable project context.
MEMORY_KINDS = (
    "goal",
    "completed_research",
    "user_preference",
    "hypothesis",
    "confirmed_conclusion",
    "open_question",
    "decision",
    "limitation",
)

#: RC12.3 project risk vocabularies.
RISK_SEVERITIES = ("low", "medium", "high", "critical")
RISK_STATUSES = ("open", "mitigated", "accepted", "closed")


class ProjectError(ValueError):
    """A project-management request the service refuses."""


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _id() -> str:
    return uuid.uuid4().hex[:12]


class ResearchProjectService:
    """Project lifecycle, research plan and milestones over the real store."""

    def __init__(self, store: Any, *, graph: Any = None) -> None:
        self.store = store
        #: optional EvidenceGraphService; when present, ``get_knowledge_base`` can join collected
        #: items to the project's real evidence sources. It is not required for lifecycle/plan/
        #: collection operations, which live entirely in the store.
        self.graph = graph
        #: optional RC13 literature search engine; when present, ``search_literature`` and
        #: ``fetch_literature_by_doi`` can run real provider retrieval and persist the results.
        self.search = None
        #: optional RC13 model literature reader; when present, ``read_literature`` can ask a
        #: real LLM for a structured reading and falls back to the deterministic reader on failure.
        self.reader = None

    # ------------------------------------------------------------------ projects
    def create_project(
        self,
        name: str,
        root: str,
        *,
        topic: str = "",
        description: str = "",
        discipline: str = "",
        research_questions: list[str] | None = None,
        scope: str = "",
        method: str = "",
        tags: list[str] | None = None,
        members: list[str] | None = None,
        config: dict[str, Any] | None = None,
        goals: list[str] | None = None,
    ) -> dict[str, Any]:
        name = (name or "").strip()
        if not name:
            raise ProjectError("a project needs a name")
        if not (root or "").strip():
            raise ProjectError("a project needs a root directory")
        project = self.store.add_project(
            name, root, topic=topic, description=description, discipline=discipline,
            research_questions=research_questions, scope=scope, method=method,
            tags=tags, members=members, config=config, goals=goals,
        )
        self.store.audit("project_create", {"projectId": project["project_id"], "topic": topic})
        return project

    def get_project(self, project_id: str) -> dict[str, Any]:
        return self.store.get_project(project_id)

    def list_projects(self, include_archived: bool = False) -> list[dict[str, Any]]:
        return self.store.list_projects(include_archived=include_archived)

    def search_projects(self, query: str, *, include_archived: bool = False) -> list[dict[str, Any]]:
        """Search projects by name/topic/description/discipline/tags (real store query)."""
        return self.store.search_projects(query, include_archived=include_archived)

    def clone_project(self, project_id: str, *, name: str = "") -> dict[str, Any]:
        """Clone a project's management-layer state into a fresh, writable project.

        The clone gets a new project id, a fresh root, the source project's
        research metadata/plan/memory/risks/collection and a copy of its research
        log. It never mutates the source and never re-attaches the source's
        evidence/revision domain records.
        """
        source = self.store.get_project(project_id)
        new_name = (name or "").strip() or f"{source['name']}（副本）"
        new_root = f"{source['root']}-clone-{uuid.uuid4().hex[:6]}"
        clone = self.store.add_project(
            new_name, new_root,
            topic=source.get("topic", ""),
            description=source.get("description", ""),
            discipline=source.get("discipline", ""),
            research_questions=list(source.get("research_questions") or []),
            scope=source.get("scope", ""),
            method=source.get("method", ""),
            tags=list(source.get("tags") or []),
            members=list(source.get("members") or []),
            config=dict(source.get("config") or {}),
            goals=list(source.get("goals") or []),
        )
        for phase in self.store.list_phases(project_id):
            self.store.add_phase(
                clone["project_id"], phase["title"],
                description=phase["description"], order_index=phase["order_index"],
            )
        for milestone in self.store.list_milestones(project_id):
            self.store.add_milestone(
                clone["project_id"], milestone["title"],
                description=milestone["description"],
                workflow_stage=milestone["workflow_stage"],
                depends_on=list(milestone["depends_on"] or []),
            )
        for memory in self.store.list_memories(project_id):
            self.store.add_memory(
                clone["project_id"], memory["kind"], memory["body"],
                title=memory["title"], memory_id=f"mem_{uuid.uuid4().hex[:12]}",
            )
        for risk in self.store.list_risks(project_id):
            self.store.add_risk(
                clone["project_id"], risk["title"],
                detail=risk["detail"], severity=risk["severity"],
                risk_id=f"rsk_{uuid.uuid4().hex[:12]}",
            )
        for item in self.store.list_collection(project_id):
            self.store.add_collection_item(
                clone["project_id"],
                title=item["title"],
                authors=list(item["authors"] or []),
                doi=item["doi"],
                doi_normalized=item["doi_normalized"],
                title_normalized=item["title_normalized"],
                year=item["year"],
                url=item["url"],
                source_id=item["source_id"],
                tags=list(item["tags"] or []),
                verification_state=item["verification_state"],
                item_id=f"itm_{uuid.uuid4().hex[:12]}",
            )
        self.store.audit("project_clone", {"source": project_id, "clone": clone["project_id"]})
        return clone

    def update_project(
        self,
        project_id: str,
        *,
        name: str | None = None,
        topic: str | None = None,
        description: str | None = None,
        discipline: str | None = None,
        research_questions: list[str] | None = None,
        scope: str | None = None,
        method: str | None = None,
        tags: list[str] | None = None,
        members: list[str] | None = None,
        config: dict[str, Any] | None = None,
        goals: list[str] | None = None,
    ) -> dict[str, Any]:
        self._require_writable(project_id)
        if name is not None and not name.strip():
            raise ProjectError("a project name cannot be blank")
        project = self.store.update_project(
            project_id, name=name, topic=topic, description=description, discipline=discipline,
            research_questions=research_questions, scope=scope, method=method,
            tags=tags, members=members, config=config, goals=goals,
        )
        self.store.audit("project_update", {"projectId": project_id})
        return project

    def set_project_status(self, project_id: str, status: str) -> dict[str, Any]:
        if status not in PROJECT_STATUSES:
            raise ProjectError(f"unknown project status: {status}")
        current = str(self.store.get_project(project_id).get("status") or PROJECT_ACTIVE)
        if status == current:
            return self.store.get_project(project_id)
        if status not in _PROJECT_TRANSITIONS.get(current, set()):
            raise ProjectError(f"illegal project status transition: {current} -> {status}")
        project = self.store.set_project_status(
            project_id, status, completed=status == PROJECT_COMPLETED
        )
        self.store.audit("project_status", {"projectId": project_id, "from": current, "to": status})
        return project

    def archive_project(self, project_id: str) -> dict[str, Any]:
        return self.set_project_status(project_id, PROJECT_ARCHIVED)

    def _require_writable(self, project_id: str) -> None:
        project = self.store.get_project(project_id)
        if str(project.get("status")) == PROJECT_ARCHIVED:
            raise ProjectError(f"project {project_id} is archived and cannot be modified")

    # ------------------------------------------------------------------ phases
    def add_phase(
        self,
        project_id: str,
        title: str,
        *,
        description: str = "",
        order_index: int = 0,
    ) -> dict[str, Any]:
        self._require_writable(project_id)
        if not (title or "").strip():
            raise ProjectError("a phase needs a title")
        phase = self.store.add_phase(
            project_id, title.strip(), description=description, order_index=order_index
        )
        self.store.audit("project_phase_add", {"projectId": project_id, "phaseId": phase["phase_id"]})
        return phase

    def list_phases(self, project_id: str) -> list[dict[str, Any]]:
        self.store.get_project(project_id)  # 404-equivalent if the project does not exist
        return self.store.list_phases(project_id)

    def get_phase(self, project_id: str, phase_id: str) -> dict[str, Any]:
        return self.store.get_phase(project_id, phase_id)

    def set_phase_status(self, project_id: str, phase_id: str, status: str) -> dict[str, Any]:
        if status not in PHASE_STATUSES:
            raise ProjectError(f"unknown phase status: {status}")
        self._require_writable(project_id)
        self.get_phase(project_id, phase_id)
        return self.store.set_phase_status(project_id, phase_id, status)

    # ------------------------------------------------------ RC12.5 project long-term memory
    def add_memory(
        self,
        project_id: str,
        kind: str,
        body: str,
        *,
        title: str = "",
    ) -> dict[str, Any]:
        self._require_writable(project_id)
        if kind not in MEMORY_KINDS:
            raise ProjectError(f"unknown project memory kind: {kind}")
        if not (body or "").strip():
            raise ProjectError("a project memory entry needs a body")
        memory = self.store.add_memory(project_id, kind, body, title=title)
        self.store.audit("project_memory_add", {"projectId": project_id, "kind": kind})
        return memory

    def list_memories(
        self, project_id: str, *, kind: str | None = None
    ) -> list[dict[str, Any]]:
        self.store.get_project(project_id)
        return self.store.list_memories(project_id, kind=kind)

    def get_memory(self, project_id: str, memory_id: str) -> dict[str, Any]:
        return self.store.get_memory(project_id, memory_id)

    def update_memory(
        self, project_id: str, memory_id: str, *, title: str | None = None, body: str | None = None
    ) -> dict[str, Any]:
        self._require_writable(project_id)
        return self.store.update_memory(project_id, memory_id, title=title, body=body)

    def project_context(self, project_id: str) -> dict[str, Any]:
        """Compose a project's durable context for prompts and the memory panel.

        Everything returned here is a real read from the project's own rows - no
        cross-project memory is ever merged in.
        """
        project = self.store.get_project(project_id)
        memories = self.store.list_memories(project_id)
        grouped: dict[str, list[dict[str, Any]]] = {}
        for memory in memories:
            grouped.setdefault(memory["kind"], []).append(memory)
        return {
            "projectId": project_id,
            "name": project["name"],
            "topic": project["topic"],
            "goals": project.get("goals") or [],
            "researchQuestions": project.get("research_questions") or [],
            "scope": project.get("scope", ""),
            "method": project.get("method", ""),
            "members": project.get("members") or [],
            "status": project["status"],
            "memory": grouped,
            "memoryCount": len(memories),
        }

    # -------------------------------------------------------------- RC12.3 project risks
    def add_risk(
        self,
        project_id: str,
        title: str,
        *,
        detail: str = "",
        severity: str = "medium",
    ) -> dict[str, Any]:
        self._require_writable(project_id)
        if not (title or "").strip():
            raise ProjectError("a project risk needs a title")
        if severity not in RISK_SEVERITIES:
            raise ProjectError(f"unknown project risk severity: {severity}")
        risk = self.store.add_risk(project_id, title.strip(), detail=detail, severity=severity)
        self.store.audit("project_risk_add", {"projectId": project_id, "severity": severity})
        return risk

    def list_risks(self, project_id: str, *, status: str | None = None) -> list[dict[str, Any]]:
        self.store.get_project(project_id)
        return self.store.list_risks(project_id, status=status)

    def set_risk_status(self, project_id: str, risk_id: str, status: str) -> dict[str, Any]:
        self._require_writable(project_id)
        return self.store.set_risk_status(project_id, risk_id, status)

    # ---------------------------------------------------------------- milestones
    def add_milestone(
        self,
        project_id: str,
        title: str,
        *,
        phase_id: str = "",
        description: str = "",
        workflow_stage: str = "",
        depends_on: list[str] | None = None,
    ) -> dict[str, Any]:
        self._require_writable(project_id)
        if not (title or "").strip():
            raise ProjectError("a milestone needs a title")
        if phase_id:
            self.get_phase(project_id, phase_id)  # a milestone must reference a real phase
        milestone = self.store.add_milestone(
            project_id,
            title.strip(),
            phase_id=phase_id,
            description=description,
            workflow_stage=workflow_stage,
            depends_on=depends_on or [],
        )
        self.store.audit(
            "project_milestone_add",
            {"projectId": project_id, "milestoneId": milestone["milestone_id"]},
        )
        return milestone

    def list_milestones(self, project_id: str) -> list[dict[str, Any]]:
        self.store.get_project(project_id)
        return self.store.list_milestones(project_id)

    def get_milestone(self, project_id: str, milestone_id: str) -> dict[str, Any]:
        return self.store.get_milestone(project_id, milestone_id)

    def set_milestone_status(self, project_id: str, milestone_id: str, status: str) -> dict[str, Any]:
        if status not in MILESTONE_STATUSES:
            raise ProjectError(f"unknown milestone status: {status}")
        self._require_writable(project_id)
        self.get_milestone(project_id, milestone_id)
        return self.store.set_milestone_status(project_id, milestone_id, status)

    # ---------------------------------------------------------------- collection
    def add_to_collection(
        self,
        project_id: str,
        *,
        title: str = "",
        authors: list[str] | None = None,
        doi: str = "",
        year: int | None = None,
        url: str = "",
        source_id: str = "",
        tags: list[str] | None = None,
        verification_state: str = "unverified",
    ) -> dict[str, Any]:
        """Collect a literature item, deduplicated by DOI (preferred) or normalized title.

        Deduplication is real: re-collecting an item that already exists (by DOI or title) returns
        the existing record rather than creating a duplicate. The verification state is recorded as
        given and never upgraded to ``verified`` here - a collection never fabricates verification.
        """

        self._require_writable(project_id)
        doi_norm = _normalize_doi(doi)
        title_norm = _normalize_title(title)
        if not doi_norm and not title_norm:
            raise ProjectError("a collection item needs a DOI or a title")

        existing = self.store.find_collection_item(
            project_id, doi_normalized=doi_norm, title_normalized=title_norm
        )
        if existing is not None:
            return existing

        item = self.store.add_collection_item(
            project_id,
            f"col_{_id()}",
            title=title,
            authors=authors or [],
            doi=doi,
            doi_normalized=doi_norm,
            title_normalized=title_norm,
            year=year,
            url=url,
            source_id=source_id,
            tags=tags or [],
            verification_state=verification_state,
        )
        self.store.audit("collection_add", {"projectId": project_id, "itemId": item["item_id"]})
        return item

    def collect_source(
        self, project_id: str, source: dict[str, Any], *, tags: list[str] | None = None
    ) -> dict[str, Any]:
        """Collect an existing evidence-graph Source into the project knowledge base.

        The item mirrors the source's **real** verification state; it is never marked verified on
        its own. ``source_id`` is bound so the collection and the evidence graph stay linked.
        """

        self._require_writable(project_id)
        verification = str(source.get("doi_verification") or "unverified")
        return self.add_to_collection(
            project_id,
            title=str(source.get("title") or ""),
            authors=list(source.get("authors") or []),
            doi=str(source.get("doi") or ""),
            year=source.get("year"),
            url=str(source.get("url") or ""),
            source_id=str(source.get("source_id") or ""),
            tags=tags,
            verification_state=verification,
        )

    def list_collection(self, project_id: str) -> list[dict[str, Any]]:
        self.store.get_project(project_id)
        return self.store.list_collection(project_id)

    def get_collection_item(self, project_id: str, item_id: str) -> dict[str, Any]:
        return self.store.get_collection_item(project_id, item_id)

    def set_collection_tags(
        self, project_id: str, item_id: str, tags: list[str]
    ) -> dict[str, Any]:
        self._require_writable(project_id)
        self.get_collection_item(project_id, item_id)
        return self.store.update_collection_tags(project_id, item_id, tags)

    def remove_from_collection(self, project_id: str, item_id: str) -> None:
        self._require_writable(project_id)
        self.get_collection_item(project_id, item_id)
        self.store.remove_collection_item(project_id, item_id)

    def get_knowledge_base(self, project_id: str) -> dict[str, Any]:
        """The project's knowledge base: collected items joined to the real evidence graph.

        Each collected item reports whether it is bound to a real evidence ``source_id`` and, when
        it is, mirrors that source's real verification state. Nothing is reported as verified unless
        the underlying evidence-graph source actually carries that state.
        """

        self.store.get_project(project_id)
        items = []
        verified_count = 0
        bound_count = 0
        for item in self.store.list_collection(project_id):
            linked = {}
            source_id = item.get("source_id") or ""
            if source_id:
                try:
                    source = self._evidence_source(project_id, source_id)
                    linked = {
                        "sourceId": source["source_id"],
                        "verificationState": str(source.get("doi_verification") or "unverified"),
                        "evidenceCount": self._source_evidence_count(project_id, source_id),
                    }
                    bound_count += 1
                    if str(source.get("doi_verification")) == "verified":
                        verified_count += 1
                except Exception:  # noqa: BLE001 - a dangling source id is reported, not fabricated
                    _log.debug("suppressed exception at %s:%d: %s", __name__, 555, sys.exc_info()[1])
                    linked = {
                        "sourceId": source_id,
                        "verificationState": "unverified",
                        "evidenceCount": 0,
                        "linked": False,
                    }
            items.append({**item, "linked": linked})
        return {
            "projectId": project_id,
            "itemCount": len(items),
            "boundToEvidenceCount": bound_count,
            "verifiedCount": verified_count,
            "items": items,
        }

    def _evidence_source(self, project_id: str, source_id: str) -> dict[str, Any]:
        """Read a source from the evidence graph if the service is wired to one."""

        graph = getattr(self, "graph", None)
        if graph is None:
            raise ProjectError("no evidence graph attached to this project service")
        return graph.get_source(project_id, source_id)

    def _source_evidence_count(self, project_id: str, source_id: str) -> int:
        graph = getattr(self, "graph", None)
        if graph is None:
            return 0
        return len(graph.get_source_evidence(project_id, source_id))

    # ------------------------------------------------ RC13 literature knowledge engine
    def search_literature(
        self,
        project_id: str,
        query: str,
        *,
        providers: list[str] | None = None,
        limit: int = 10,
        collect: bool = False,
        strategy: str = "keyword",
        keywords: list[str] | None = None,
    ) -> dict[str, Any]:
        """Run a real literature search and optionally collect the results.

        Delegates to the attached RC13 search engine (real provider adapters). The returned
        works are **candidates** - a search hit is never reported as a verified source. When
        ``collect`` is set, each unique work is deduplicated into the project collection with
        its real metadata and quality score; verification is recorded as given and never
        fabricated here.
        """

        self.store.get_project(project_id)
        engine = getattr(self, "search", None)
        if engine is None:
            raise ProjectError("no literature search engine attached to this project service")
        result = engine.search(
            query,
            providers=providers,
            limit=limit,
            strategy=strategy,
            keywords=keywords,
            project_id=project_id,
        )
        collected = []
        if collect:
            for work in result.works:
                try:
                    item = self._collect_work(project_id, work)
                    collected.append(item["item_id"])
                except ProjectError:
                    continue
        return {
            "query": result.query,
            "strategy": result.strategy,
            "status": result.status,
            "errors": result.errors,
            "perProvider": result.per_provider,
            "merged": result.merged,
            "elapsedMs": result.elapsed_ms,
            "count": len(result.works),
            "works": [work.describe() for work in result.works],
            "collected": collected,
        }

    def fetch_literature_by_doi(
        self,
        project_id: str,
        doi: str,
        *,
        providers: list[str] | None = None,
        collect: bool = False,
    ) -> dict[str, Any]:
        """Fetch one work by DOI from the real providers and optionally collect it."""

        self.store.get_project(project_id)
        engine = getattr(self, "search", None)
        if engine is None:
            raise ProjectError("no literature search engine attached to this project service")
        works = engine.fetch_by_doi(doi, providers=providers)
        collected = []
        if collect:
            for work in works:
                item = self._collect_work(project_id, work)
                collected.append(item["item_id"])
        return {
            "doi": doi,
            "count": len(works),
            "works": [work.describe() for work in works],
            "collected": collected,
        }

    def _collect_work(self, project_id: str, work: Any) -> dict[str, Any]:
        """Collect one provider Work into the project collection with real metadata."""

        doi = _normalize_doi(work.doi or "")
        title = str(work.title or "")
        if not doi and not _normalize_title(title):
            raise ProjectError("a search result needs a DOI or a title to be collected")
        item = self.add_to_collection(
            project_id,
            title=title,
            authors=list(work.authors or []),
            doi=work.doi or "",
            year=work.year,
            url=work.url or "",
            tags=list(work.keywords or []),
            verification_state=work.verification or "unverified",
        )
        return self.store.update_collection_metadata(
            project_id,
            item["item_id"],
            abstract=work.abstract or "",
            keywords=list(work.keywords or []),
            citation_count=int(work.citation_count or 0),
            literature_type=work.literature_type or "",
            data_source=work.data_source or work.source or "",
            source_trust=work.source_trust or "unknown",
            quality_score=float(getattr(work, "quality_score", 0.0) or 0.0),
        )

    def list_search_history(self, project_id: str, limit: int = 100) -> list[dict[str, Any]]:
        self.store.get_project(project_id)
        return self.store.list_search_history(project_id, limit=limit)

    def add_literature_note(
        self,
        project_id: str,
        item_id: str,
        *,
        body: str,
        kind: str = "note",
        note_id: str | None = None,
    ) -> dict[str, Any]:
        self._require_writable(project_id)
        self.get_collection_item(project_id, item_id)
        if not (body or "").strip():
            raise ProjectError("a literature note needs a body")
        note = self.store.add_literature_note(
            project_id, item_id, note_id or f"note_{_id()}", body=body.strip(), kind=kind
        )
        self.store.audit("literature_note_add", {"projectId": project_id, "itemId": item_id})
        return note

    def list_literature_notes(self, project_id: str, item_id: str) -> list[dict[str, Any]]:
        self.store.get_project(project_id)
        self.get_collection_item(project_id, item_id)
        return self.store.list_literature_notes(project_id, item_id)

    def update_literature_note(
        self, project_id: str, item_id: str, note_id: str, *, body: str, kind: str | None = None
    ) -> dict[str, Any]:
        self._require_writable(project_id)
        self.get_collection_item(project_id, item_id)
        if not (body or "").strip():
            raise ProjectError("a literature note needs a body")
        return self.store.update_literature_note(
            project_id, item_id, note_id, body=body.strip(), kind=kind
        )

    def remove_literature_note(self, project_id: str, item_id: str, note_id: str) -> None:
        self._require_writable(project_id)
        self.get_collection_item(project_id, item_id)
        self.store.remove_literature_note(project_id, item_id, note_id)

    def read_literature(
        self,
        project_id: str,
        item_id: str,
        *,
        text: str = "",
    ) -> dict[str, Any]:
        """Run the literature reading agent over a real item's text.

        ``text`` is the source text when supplied (e.g. from PDF extraction); when omitted the
        item's stored abstract is used. The reading is deterministic by default (real sentences
        only, source="rule"). When a model reader is attached via ``self.reader`` and it succeeds,
        the model-backed reading is returned with source="model"; any model failure falls back to
        the deterministic reader rather than fabricating a summary.
        """

        self.store.get_project(project_id)
        item = self.get_collection_item(project_id, item_id)
        source_text = (text or "").strip() or str(item.get("abstract") or "").strip()
        if not source_text:
            raise ProjectError("no text or abstract available to read this literature item")
        reader = getattr(self, "reader", None)
        readings = []
        used_source = "rule"
        if reader is not None:
            try:
                readings = reader.read(source_text)
                used_source = "model"
            except Exception as error:  # noqa: BLE001 - fall back, never fabricate
                _log.debug("suppressed exception at %s:%d: %s", __name__, 767, sys.exc_info()[1])
                readings = []
        if not readings:
            from runtime.thesis.literature_reader import deterministic_reading

            readings = deterministic_reading(source_text)
            used_source = "rule"
        return {
            "itemId": item_id,
            "sourceTextLength": len(source_text),
            "source": used_source,
            "fields": [reading.describe() for reading in readings],
        }

    # ------------------------------------------------------------ research log
    def add_log_entry(
        self,
        project_id: str,
        event: str,
        *,
        message: str = "",
        detail: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Append a real research-log entry. The log is append-only and never rewritten."""

        self._require_writable(project_id)
        self.store.get_project(project_id)
        if not (event or "").strip():
            raise ProjectError("a log entry needs an event")
        entry = self.store.add_log_entry(
            project_id, f"log_{_id()}", event.strip(), message=message, detail=detail or {}
        )
        self.store.audit("project_log", {"projectId": project_id, "event": event})
        return entry

    def list_logs(self, project_id: str, limit: int = 200) -> list[dict[str, Any]]:
        self.store.get_project(project_id)
        return self.store.list_logs(project_id, limit=limit)

    # ------------------------------------------------------------ progress
    def get_progress(self, project_id: str) -> dict[str, Any]:
        """Aggregate the project's real execution state into a progress report.

        Every number is read from actual persisted records (workflow steps, review runs, quality
        runs, revision versions, tasks, milestones, collection, evidence). Nothing is estimated:
        a stage or dimension with no record reports an empty/zero state rather than a fabricated
        completion. A stage with any failed step is reported as failed - never upgraded to done.
        """

        project = self.store.get_project(project_id)
        conn = self.store.conn

        def _scalar(sql: str, params: tuple = ()) -> int:
            row = conn.execute(sql, params).fetchone()
            return int(row[0] or 0)

        # Workflow stages (RC7): group real workflow_steps rows per stage and derive the stage's
        # state conservatively - a failed step makes the stage failed, never silently completed.
        stage_states: dict[str, list[str]] = {}
        for row in conn.execute(
            "SELECT stage, state FROM workflow_steps WHERE project_id = ?",
            (project_id,),
        ).fetchall():
            stage_states.setdefault(row["stage"], []).append(row["state"])
        workflow = {}
        for stage, states in stage_states.items():
            if "failed" in states:
                state = "failed"
            elif states and all(s == "completed" for s in states):
                state = "completed"
            elif "running" in states:
                state = "running"
            else:
                state = "pending"
            workflow[stage] = {"state": state, "steps": len(states)}

        milestones = self.store.list_milestones(project_id)
        milestone_total = len(milestones)
        milestone_achieved = sum(1 for m in milestones if m["status"] == "achieved")

        task_states = {
            row["state"]: row["n"]
            for row in conn.execute(
                "SELECT state, COUNT(*) AS n FROM tasks WHERE project_id = ? GROUP BY state",
                (project_id,),
            ).fetchall()
        }

        graph = self.graph
        if graph is not None:
            evidence_stats = {
                "claims": len(graph.list_claims(project_id)),
                "evidence": len(graph.list_evidence(project_id)),
                "sources": len(graph.list_sources(project_id)),
            }
        else:
            evidence_stats = {
                "claims": _scalar(
                    "SELECT COUNT(*) FROM evidence_claims WHERE project_id = ?", (project_id,)
                ),
                "evidence": _scalar(
                    "SELECT COUNT(*) FROM evidence_segments WHERE project_id = ?", (project_id,)
                ),
                "sources": _scalar(
                    "SELECT COUNT(*) FROM evidence_sources WHERE project_id = ?", (project_id,)
                ),
            }

        return {
            "projectId": project_id,
            "status": project["status"],
            "workflow": {
                "stageCount": len(workflow),
                "stages": workflow,
            },
            "dag": {
                "runs": _scalar("SELECT COUNT(*) FROM dag_runs WHERE project_id = ?", (project_id,)),
                "nodes": _scalar(
                    "SELECT COUNT(*) FROM dag_nodes n JOIN dag_runs r ON r.dag_id = n.dag_id"
                    " WHERE r.project_id = ?",
                    (project_id,),
                ),
            },
            "milestones": {
                "total": milestone_total,
                "achieved": milestone_achieved,
            },
            "tasks": {"byState": task_states, "total": sum(task_states.values())},
            "review": {
                "runs": _scalar(
                    "SELECT COUNT(*) FROM review_runs WHERE project_id = ?", (project_id,)
                ),
                "findings": _scalar(
                    "SELECT COUNT(*) FROM review_findings WHERE project_id = ?", (project_id,)
                ),
                "conflicts": _scalar(
                    "SELECT COUNT(*) FROM review_conflicts WHERE project_id = ?", (project_id,)
                ),
            },
            "quality": {
                "runs": _scalar(
                    "SELECT COUNT(*) FROM quality_runs WHERE project_id = ?", (project_id,)
                ),
            },
            "revision": {
                "runs": _scalar(
                    "SELECT COUNT(*) FROM revision_runs WHERE project_id = ?", (project_id,)
                ),
                "versions": _scalar(
                    "SELECT COUNT(*) FROM revision_versions WHERE project_id = ?", (project_id,)
                ),
            },
            "collection": {
                "items": len(self.store.list_collection(project_id)),
            },
            "budget": self._budget_stats(project_id),
            "evidence": evidence_stats,
            "logs": _scalar(
                "SELECT COUNT(*) FROM project_logs WHERE project_id = ?", (project_id,)
            ),
        }

    def _budget_stats(self, project_id: str) -> dict[str, Any]:
        """Real project cost/budget view, aggregated from the store's budget ledger.

        Everything here is a genuine SUM over ``llm_call_log`` and ``budget_ledger``
        rows scoped to this project's real tasks - never a model-declared estimate.
        """

        project = self.store.get_project(project_id)
        now = datetime.now(timezone.utc).astimezone()
        day = now.strftime("%Y-%m-%d")
        conn = self.store.conn
        task_ids = [
            row["task_id"]
            for row in conn.execute("SELECT task_id FROM tasks WHERE project_id = ?", (project_id,)).fetchall()
        ]
        if not task_ids:
            return {"day": day, "tasks": 0, "calls": 0, "tokens": 0, "costCny": 0.0, "ledgerEntries": 0}
        placeholders = ",".join("?" * len(task_ids))
        call_row = conn.execute(
            f"SELECT COUNT(*) AS calls,"
            f" COALESCE(SUM(input_tokens + output_tokens), 0) AS tokens,"
            f" COALESCE(SUM(actual_cost), 0) AS cost FROM llm_call_log WHERE task_id IN ({placeholders})",
            task_ids,
        ).fetchone()
        ledger_row = conn.execute(
            f"SELECT COUNT(*) AS entries FROM budget_ledger WHERE task_id IN ({placeholders})",
            task_ids,
        ).fetchone()
        return {
            "day": day,
            "tasks": len(task_ids),
            "calls": int(call_row["calls"] or 0),
            "tokens": int(call_row["tokens"] or 0),
            "costCny": float(call_row["cost"] or 0.0),
            "ledgerEntries": int(ledger_row["entries"] or 0),
        }

    # ------------------------------------------------------------------ views
    def get_research_plan(self, project_id: str) -> dict[str, Any]:
        """The project's plan: its phases with the milestones nested inside each phase."""

        project = self.store.get_project(project_id)
        phases = []
        for phase in self.store.list_phases(project_id):
            milestones = [
                m
                for m in self.store.list_milestones(project_id)
                if m["phase_id"] == phase["phase_id"]
            ]
            phases.append({**phase, "milestones": milestones})
        orphan = [
            m
            for m in self.store.list_milestones(project_id)
            if not m["phase_id"]
        ]
        return {
            "projectId": project_id,
            "name": project["name"],
            "status": project["status"],
            "phases": phases,
            "unassignedMilestones": orphan,
        }

    # ------------------------------------------------------------------ export / import
    def export_project(self, project_id: str) -> dict[str, Any]:
        """Export a project's management-layer state as a structured, hashable payload.

        The export covers the RC9 management state (metadata, phases, milestones, collection,
        logs). It deliberately does **not** re-export the evidence/revision domain records - those
        live in their own modules and their integrity is the responsibility of RC6/RC8; this keeps
        RC9 from duplicating them. The payload carries a content hash for import/restore verification.
        """

        project = self.store.get_project(project_id)
        phases = self.store.list_phases(project_id)
        milestones = self.store.list_milestones(project_id)
        collection = self.store.list_collection(project_id)
        logs = self.store.list_logs(project_id, limit=100000)
        payload = {
            "format": "rf.project.v1",
            "project": {
                "project_id": project["project_id"],
                "name": project["name"],
                "root": project["root"],
                "topic": project["topic"],
                "description": project["description"],
                "discipline": project["discipline"],
                "status": project["status"],
            },
            "phases": [
                {k: p[k] for k in ("phase_id", "title", "description", "order_index", "status")}
                for p in phases
            ],
            "milestones": [
                {k: m[k] for k in ("milestone_id", "phase_id", "title", "description",
                                   "workflow_stage", "depends_on", "status")}
                for m in milestones
            ],
            "collection": [
                {k: c[k] for k in ("item_id", "title", "authors", "doi", "year", "url",
                                   "source_id", "tags", "verification_state")}
                for c in collection
            ],
            "logs": [{"event": l["event"], "message": l["message"], "detail": l["detail"]} for l in logs],
        }
        payload["content_sha256"] = self._payload_hash(payload)
        return payload

    @staticmethod
    def _payload_hash(payload: dict[str, Any]) -> str:
        import hashlib

        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def import_project(
        self,
        payload: dict[str, Any],
        *,
        new_project_id: str = "",
        root: str = "",
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Import a project from an exported payload, verifying its content hash.

        Imports into a new project id by default (a fresh project is created with the exported
        metadata). ``overwrite`` applies the payload to an existing ``new_project_id``, clearing its
        management-layer children first - it never silently merges or fabricates. A payload whose
        recorded hash does not match its content is refused.
        """

        if not isinstance(payload, dict):
            raise ProjectError("an import needs a project payload object")
        if payload.get("format") != "rf.project.v1":
            raise ProjectError(f"unsupported project payload format: {payload.get('format')!r}")
        # Verify the hash against the content (ignoring the recorded hash field itself).
        recorded = str(payload.get("content_sha256") or "")
        # Only the canonical payload keys were hashed at export time; routing fields such as
        # ``root``/``overwrite`` may be carried alongside the payload and must not affect the
        # integrity check.
        canonical = {k: payload[k] for k in ("format", "project", "phases", "milestones",
                                            "collection", "logs") if k in payload}
        if self._payload_hash(canonical) != recorded:
            raise ProjectError("project payload hash does not match its content")

        source = payload.get("project") or {}
        project_root = root or str(source.get("root") or "")
        target_id = new_project_id
        if target_id:
            if not self.store.project_exists(target_id):
                raise ProjectError(f"unknown target project for import: {target_id}")
            if not overwrite:
                raise ProjectError(
                    f"target project {target_id} already exists; pass overwrite to replace it"
                )
            self._clear_management_state(target_id)
        else:
            if not project_root:
                raise ProjectError("an import needs a target root or an existing project to overwrite")
            target = self.store.add_project(
                str(source.get("name") or "Imported project"),
                project_root,
                topic=str(source.get("topic") or ""),
                description=str(source.get("description") or ""),
                discipline=str(source.get("discipline") or ""),
            )
            target_id = target["project_id"]

        # Re-apply metadata (only for an overwrite of an existing project).
        self.store.update_project(
            target_id,
            name=str(source.get("name") or ""),
            topic=str(source.get("topic") or ""),
            description=str(source.get("description") or ""),
            discipline=str(source.get("discipline") or ""),
        )
        self._apply_phases(target_id, payload.get("phases") or [])
        self._apply_milestones(target_id, payload.get("milestones") or [])
        self._apply_collection(target_id, payload.get("collection") or [])
        self._apply_logs(target_id, payload.get("logs") or [])
        self.store.audit("project_import", {"projectId": target_id, "source": source.get("project_id")})
        return self.store.get_project(target_id)

    def _clear_management_state(self, project_id: str) -> None:
        with self.store.conn:
            self.store.conn.execute(
                "DELETE FROM project_phases WHERE project_id = ?", (project_id,)
            )
            self.store.conn.execute(
                "DELETE FROM project_milestones WHERE project_id = ?", (project_id,)
            )
            self.store.conn.execute(
                "DELETE FROM project_collection_items WHERE project_id = ?", (project_id,)
            )
            self.store.conn.execute("DELETE FROM project_logs WHERE project_id = ?", (project_id,))

    def _apply_phases(self, project_id: str, phases: list[dict[str, Any]]) -> None:
        for phase in phases:
            record = self.store.add_phase(
                project_id,
                str(phase.get("title") or ""),
                description=str(phase.get("description") or ""),
                order_index=int(phase.get("order_index") or 0),
            )
            if phase.get("status"):
                self.store.set_phase_status(project_id, record["phase_id"], str(phase["status"]))

    def _apply_milestones(self, project_id: str, milestones: list[dict[str, Any]]) -> None:
        created: dict[str, str] = {}
        for milestone in milestones:
            phase_id = str(milestone.get("phase_id") or "")
            record = self.store.add_milestone(
                project_id,
                str(milestone.get("title") or ""),
                phase_id=phase_id,
                description=str(milestone.get("description") or ""),
                workflow_stage=str(milestone.get("workflow_stage") or ""),
                depends_on=list(milestone.get("depends_on") or []),
            )
            old_id = str(milestone.get("milestone_id") or "")
            if old_id:
                created[old_id] = record["milestone_id"]
            if milestone.get("status"):
                self.store.set_milestone_status(
                    project_id, record["milestone_id"], str(milestone["status"])
                )
        # Rewrite depends_on references now that ids are known.
        for milestone in milestones:
            old_id = str(milestone.get("milestone_id") or "")
            if old_id in created:
                mapped = [created.get(d, d) for d in (milestone.get("depends_on") or [])]
                with self.store.conn:
                    self.store.conn.execute(
                        "UPDATE project_milestones SET depends_on = ?"
                        " WHERE project_id = ? AND milestone_id = ?",
                        (json.dumps(mapped, ensure_ascii=False), project_id, created[old_id]),
                    )

    def _apply_collection(self, project_id: str, items: list[dict[str, Any]]) -> None:
        for item in items:
            try:
                self.store.add_collection_item(
                    project_id,
                    f"col_{_id()}",
                    title=str(item.get("title") or ""),
                    authors=list(item.get("authors") or []),
                    doi=str(item.get("doi") or ""),
                    doi_normalized=_normalize_doi(str(item.get("doi") or "")),
                    title_normalized=_normalize_title(str(item.get("title") or "")),
                    year=item.get("year"),
                    url=str(item.get("url") or ""),
                    source_id=str(item.get("source_id") or ""),
                    tags=list(item.get("tags") or []),
                    verification_state=str(item.get("verification_state") or "unverified"),
                )
            except Exception as error:  # noqa: BLE001 - a duplicate item must not abort the import
                _log.debug("suppressed exception at %s:%d: %s", __name__, 1184, sys.exc_info()[1])
                if "UNIQUE" not in str(error).upper():
                    raise

    def _apply_logs(self, project_id: str, logs: list[dict[str, Any]]) -> None:
        for entry in logs:
            self.store.add_log_entry(
                project_id,
                f"log_{_id()}",
                str(entry.get("event") or "import"),
                message=str(entry.get("message") or ""),
                detail=entry.get("detail") or {},
            )

    # ------------------------------------------------------------------ snapshots
    def create_snapshot(self, project_id: str, *, label: str = "") -> dict[str, Any]:
        """Capture a project's management-layer state as a snapshot for later restore."""

        self.store.get_project(project_id)
        payload = self.export_project(project_id)
        snapshot_id = f"snp_{_id()}"
        snapshot = self.store.add_snapshot(
            project_id,
            snapshot_id,
            json.dumps(payload, ensure_ascii=False),
            payload["content_sha256"],
            snapshot_for=label,
        )
        self.store.audit("project_snapshot", {"projectId": project_id, "snapshotId": snapshot_id})
        return snapshot

    def list_snapshots(self, project_id: str) -> list[dict[str, Any]]:
        self.store.get_project(project_id)
        return self.store.list_snapshots(project_id)

    def restore_snapshot(self, project_id: str, snapshot_id: str, *, overwrite: bool = True) -> dict[str, Any]:
        """Restore a project's management-layer state from a snapshot, verifying its hash."""

        snapshot = self.store.get_snapshot(project_id, snapshot_id)
        try:
            payload = json.loads(snapshot["payload"])
        except json.JSONDecodeError as error:
            raise ProjectError(f"snapshot payload is not valid JSON: {snapshot_id}") from error
        if payload.get("content_sha256") != snapshot["content_sha256"]:
            raise ProjectError(f"snapshot {snapshot_id} hash does not match its payload")
        return self.import_project(
            payload, new_project_id=project_id, root=self.store.get_project(project_id)["root"],
            overwrite=overwrite,
        )

    # ------------------------------------------------------------------ version view
    def list_versions(self, project_id: str) -> list[dict[str, Any]]:
        """Project-level view of the paper versions (RC8's revision_versions), read-only."""

        self.store.get_project(project_id)
        return [
            {
                "version_id": row["version_id"],
                "run_id": row["run_id"],
                "version_index": row["version_index"],
                "parent_version_id": row["parent_version_id"],
                "content_sha256": row["content_sha256"],
                "created_at": row["created_at"],
            }
            for row in self.store.conn.execute(
                "SELECT * FROM revision_versions WHERE project_id = ?"
                " ORDER BY version_index, rowid",
                (project_id,),
            ).fetchall()
        ]


__all__ = [
    "PROJECT_ACTIVE", "PROJECT_PAUSED", "PROJECT_COMPLETED", "PROJECT_ARCHIVED",
    "PROJECT_STATUSES",
    "PHASE_PENDING", "PHASE_IN_PROGRESS", "PHASE_COMPLETED", "PHASE_STATUSES",
    "MILESTONE_PENDING", "MILESTONE_IN_PROGRESS", "MILESTONE_ACHIEVED", "MILESTONE_SKIPPED",
    "MILESTONE_STATUSES",
    "ProjectError", "ResearchProjectService",
]
