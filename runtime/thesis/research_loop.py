"""RC20: end-to-end research loop.

The loop wires the already-verified modules together:

    literature -> evidence -> design -> analysis -> writing -> quality -> review -> delivery

It deliberately does **not** synthesize missing work. Each step checks the real project
state; when an input is absent the step is recorded as ``blocked`` with the reason
(for example "no literature records") instead of pretending to have produced content.
Only ``quality`` and ``collaboration`` actively execute services, and both are the real
RC18/RC19 implementations over the real database.

Every run and step is persisted, so a run can be inspected, resumed, and audited. A
``partial`` run is the honest outcome when some steps are blocked.
"""

from __future__ import annotations
import logging
import sys

import uuid
from pathlib import Path
from typing import Any, Callable

from runtime.thesis.collaboration import CollaborationService
from runtime.thesis.evidence_graph import EvidenceGraphService, _now
from runtime.thesis.quality_gate import PASS as GATE_PASS
from runtime.thesis.quality_gate import QualityGateService

STEPS: tuple[str, ...] = (
    "literature",
    "evidence",
    "design",
    "analysis",
    "writing",
    "quality",
    "collaboration",
    "delivery",
)

PENDING = "pending"
RUNNING = "running"
COMPLETED = "completed"
BLOCKED = "blocked"
FAILED = "failed"



_log = logging.getLogger(__name__)
class ResearchLoopError(ValueError):
    """A loop request the service refuses."""


class ResearchLoopService:
    """Runs and persists the end-to-end research pipeline."""

    def __init__(
        self,
        store: Any,
        graph: EvidenceGraphService,
        thesis: Any,
        quality_gate: QualityGateService,
        collaboration: CollaborationService,
    ) -> None:
        self.store = store
        self.graph = graph
        self.thesis = thesis
        self.quality_gate = quality_gate
        self.collaboration = collaboration

    # ------------------------------------------------------------------ public
    def start(
        self,
        project_id: str,
        *,
        topic: str = "",
        paper_ref: str = "",
        export_format: str = "docx",
        created_by: str = "",
    ) -> dict[str, Any]:
        self._require_workspace(project_id)
        fmt = (export_format or "docx").strip().lower()
        if fmt not in {"docx", "pdf"}:
            raise ResearchLoopError(f"unsupported export format: {fmt}")

        run_id = "loop_" + uuid.uuid4().hex[:16]
        options = {"exportFormat": fmt}
        self.store.add_research_loop_run(
            project_id,
            run_id,
            topic=topic,
            paper_ref=paper_ref,
            step_count=len(STEPS),
            options=options,
            created_by=created_by,
        )
        step_ids: dict[str, str] = {}
        for ordinal, name in enumerate(STEPS):
            step_id = "stp_" + uuid.uuid4().hex[:12]
            self.store.add_research_loop_step(
                project_id, step_id, run_id, name=name, ordinal=ordinal
            )
            step_ids[name] = step_id

        self._execute_steps(
            project_id, run_id, step_ids, paper_ref=paper_ref, export_format=fmt
        )
        return self.get_run(project_id, run_id)

    def resume(self, project_id: str, run_id: str) -> dict[str, Any]:
        run = self.store.get_research_loop_run(project_id, run_id)
        if run["state"] == RUNNING:
            raise ResearchLoopError(f"run is still marked running: {run_id}")
        steps = self.store.list_research_loop_steps(project_id, run_id)
        step_ids = {step["name"]: step["stepId"] for step in steps}
        fmt = str(run.get("options", {}).get("exportFormat") or "docx")
        self._execute_steps(
            project_id,
            run_id,
            step_ids,
            paper_ref=run.get("paperRef", ""),
            export_format=fmt,
            skip_completed=True,
        )
        return self.get_run(project_id, run_id)

    def get_run(self, project_id: str, run_id: str) -> dict[str, Any]:
        run = self.store.get_research_loop_run(project_id, run_id)
        return {
            "run": run,
            "steps": self.store.list_research_loop_steps(project_id, run_id),
        }

    def list_runs(self, project_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        return self.store.list_research_loop_runs(project_id, limit=limit)

    # ---------------------------------------------------------------- execution
    def _execute_steps(
        self,
        project_id: str,
        run_id: str,
        step_ids: dict[str, str],
        *,
        paper_ref: str,
        export_format: str,
        skip_completed: bool = False,
    ) -> None:
        completed = blocked = failed = 0
        for name in STEPS:
            step_id = step_ids[name]
            current = self.store.get_research_loop_step(project_id, step_id)
            if skip_completed and current["state"] == COMPLETED:
                completed += 1
                continue
            started_at = _now()
            self.store.update_research_loop_step(
                project_id,
                step_id,
                state=RUNNING,
                detail=current.get("detail") or {},
                started_at=started_at,
            )
            try:
                state, detail, error = self._run_step(
                    name,
                    project_id,
                    run_id=run_id,
                    paper_ref=paper_ref,
                    export_format=export_format,
                )
            except Exception as exc:  # noqa: BLE001 - one step must not abort the loop
                _log.debug("suppressed exception at %s:%d: %s", __name__, 167, sys.exc_info()[1])
                state, detail, error = FAILED, {}, f"{type(exc).__name__}: {exc}"
            self.store.update_research_loop_step(
                project_id,
                step_id,
                state=state,
                detail=detail,
                error=error,
                started_at=started_at,
                finished_at=_now(),
            )
            if state == COMPLETED:
                completed += 1
            elif state == BLOCKED:
                blocked += 1
            else:
                failed += 1

        if failed:
            final = FAILED
        elif blocked:
            final = "partial"
        else:
            final = COMPLETED
        self.store.finish_research_loop_run(
            project_id,
            run_id,
            state=final,
            completed_steps=completed,
            blocked_steps=blocked,
            failed_steps=failed,
        )

    def _run_step(
        self,
        name: str,
        project_id: str,
        *,
        run_id: str,
        paper_ref: str,
        export_format: str,
    ) -> tuple[str, dict[str, Any], str]:
        handler: Callable[..., tuple[str, dict[str, Any], str]] = getattr(
            self, f"_step_{name}"
        )
        return handler(
            project_id,
            run_id=run_id,
            paper_ref=paper_ref,
            export_format=export_format,
        )

    # ------------------------------------------------------------------- steps
    def _step_literature(
        self,
        project_id: str,
        *,
        run_id: str = "",
        paper_ref: str = "",
        export_format: str = "",
    ) -> tuple[str, dict[str, Any], str]:
        works = self.store.list_thesis_documents(project_id, "work")
        history = self.store.list_search_history(project_id, limit=1)
        detail = {"works": len(works), "searchRuns": len(history)}
        if works or history:
            return COMPLETED, detail, ""
        return BLOCKED, detail, "no literature records; run a literature search first"

    def _step_evidence(
        self,
        project_id: str,
        *,
        run_id: str = "",
        paper_ref: str = "",
        export_format: str = "",
    ) -> tuple[str, dict[str, Any], str]:
        claims = self.graph.list_claims(project_id)
        evidence = self.graph.list_evidence(project_id)
        sources = self.graph.list_sources(project_id)
        detail = {
            "claims": len(claims),
            "evidence": len(evidence),
            "sources": len(sources),
        }
        if claims and evidence and sources:
            return COMPLETED, detail, ""
        return BLOCKED, detail, "evidence graph is incomplete (claim/evidence/source)"

    def _step_design(
        self,
        project_id: str,
        *,
        run_id: str = "",
        paper_ref: str = "",
        export_format: str = "",
    ) -> tuple[str, dict[str, Any], str]:
        designs = self._count("study_designs", project_id)
        detail = {"designs": designs}
        if designs:
            return COMPLETED, detail, ""
        return BLOCKED, detail, "no study design recorded"

    def _step_analysis(
        self,
        project_id: str,
        *,
        run_id: str = "",
        paper_ref: str = "",
        export_format: str = "",
    ) -> tuple[str, dict[str, Any], str]:
        datasets = self._count("analysis_datasets", project_id)
        runs = self._count("analysis_runs", project_id)
        detail = {"datasets": datasets, "runs": runs}
        if datasets and runs:
            return COMPLETED, detail, ""
        if datasets:
            return BLOCKED, detail, "dataset present but no analysis run"
        return BLOCKED, detail, "no dataset imported"

    def _step_writing(
        self,
        project_id: str,
        *,
        run_id: str = "",
        paper_ref: str = "",
        export_format: str = "",
    ) -> tuple[str, dict[str, Any], str]:
        chapters = self.store.list_thesis_chapters(project_id)
        filled = [c for c in chapters if str(c.get("body") or "").strip()]
        detail = {"chapters": len(chapters), "written": len(filled)}
        if filled:
            return COMPLETED, detail, ""
        return BLOCKED, detail, "no chapter has content yet"

    def _step_quality(
        self,
        project_id: str,
        *,
        run_id: str = "",
        paper_ref: str = "",
        export_format: str = "",
    ) -> tuple[str, dict[str, Any], str]:
        gate = self.quality_gate.run(project_id, paper_ref=paper_ref)
        detail = {
            "runId": gate.get("runId", ""),
            "verdict": gate.get("verdict", ""),
            "reasons": gate.get("reasons", []),
        }
        if gate.get("verdict") == GATE_PASS:
            return COMPLETED, detail, ""
        return BLOCKED, detail, f"quality gate verdict: {gate.get('verdict', '')}"

    def _step_collaboration(
        self,
        project_id: str,
        *,
        run_id: str = "",
        paper_ref: str = "",
        export_format: str = "",
    ) -> tuple[str, dict[str, Any], str]:
        result = self.collaboration.run_review(project_id, paper_ref=paper_ref)
        run = result.get("run", {})
        detail = {
            "runId": run.get("runId", ""),
            "reviewRunId": run.get("reviewRunId", ""),
            "failedTasks": run.get("failedTasks", 0),
            "findings": result.get("review", {}).get("findingCount", 0),
            "conflicts": result.get("review", {}).get("conflictCount", 0),
        }
        if run.get("state") == COMPLETED:
            return COMPLETED, detail, ""
        return BLOCKED, detail, f"collaboration state: {run.get('state', '')}"

    def _step_delivery(
        self,
        project_id: str,
        *,
        run_id: str = "",
        paper_ref: str = "",
        export_format: str = "",
    ) -> tuple[str, dict[str, Any], str]:
        steps = {
            step["name"]: step
            for step in self.store.list_research_loop_steps(project_id, run_id)
        }
        if steps.get("quality", {}).get("state") != COMPLETED:
            return BLOCKED, {}, "quality gate did not pass; delivery is withheld"
        if steps.get("writing", {}).get("state") != COMPLETED:
            return BLOCKED, {}, "no written chapter to export"
        result = self.thesis.export(
            project_id, stem="researchforge", format=export_format
        )
        path = Path(str(result.get("path") or ""))
        detail = {
            "path": str(path),
            "format": result.get("format", export_format),
            "bytes": int(result.get("bytes") or 0),
            "sha256": result.get("sha256", ""),
            "exists": path.is_file(),
        }
        if not path.is_file():
            return FAILED, detail, "export did not produce a file"
        return COMPLETED, detail, ""

    # ----------------------------------------------------------------- helpers
    def _require_workspace(self, project_id: str) -> None:
        try:
            self.store.get_project(project_id)
        except Exception as error:  # noqa: BLE001  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
            _log.debug("suppressed exception at %s:%d: %s", __name__, 375, sys.exc_info()[1])
            raise ResearchLoopError(f"unknown project {project_id}") from error
        if self.store.get_thesis_project(project_id) is None:
            raise ResearchLoopError(f"no thesis workspace for project {project_id}")

    def _count(self, table: str, project_id: str) -> int:
        if table not in {"study_designs", "analysis_datasets", "analysis_runs"}:
            raise ResearchLoopError(f"unsupported table: {table}")
        row = self.store.conn.execute(
            f"SELECT COUNT(*) AS n FROM {table} WHERE project_id=?",
            (project_id,),
        ).fetchone()
        return int(row["n"] if row is not None else 0)

__all__ = [
    "STEPS",
    "PENDING",
    "RUNNING",
    "COMPLETED",
    "BLOCKED",
    "FAILED",
    "ResearchLoopError",
    "ResearchLoopService",
]
