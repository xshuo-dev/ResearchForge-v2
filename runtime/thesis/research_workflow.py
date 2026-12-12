"""RC7: end-to-end research workflow automation.

Chains the verified RC6.x capabilities into one real, executable research pipeline:

    plan -> literature -> verify -> pdf -> evidence -> methodology
         -> claim_verify -> review -> (approval) -> quality -> draft

Each stage is a **real executor**, not a static placeholder: planning is deterministic,
literature retrieval calls the real Crossref client, verification/PDF/evidence/claim-verify/
review/quality drive the real Evidence Graph services, and the draft stage assembles a
structured draft from the verified claims and evidence. The only model-dependent step --
full, polished prose generation -- is explicitly marked and, because the real-model path is
environment-blocked, the draft stage produces a **deterministic assembly** and records that
full prose generation requires a model. Nothing is fabricated.

The orchestrator persists every stage's state so a run can be resumed after a crash and a
failed stage can be retried. A user approval gate sits between review and draft. No stage is
ever reported as complete unless it actually ran and produced its output.
"""

from __future__ import annotations
import logging
import sys

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from runtime.thesis.evidence_graph import EvidenceGraphService, _now

# ---- stage states ----------------------------------------------------------
PENDING = "pending"
RUNNING = "running"
COMPLETED = "completed"
FAILED = "failed"
WAITING_APPROVAL = "waiting_approval"
SKIPPED = "skipped"

# ---- run states ------------------------------------------------------------
RUN_PENDING = "pending"
RUN_RUNNING = "running"
RUN_WAITING_APPROVAL = "waiting_approval"
RUN_COMPLETED = "completed"
RUN_FAILED = "failed"
RUN_REJECTED = "rejected"



_log = logging.getLogger(__name__)
class WorkflowError(ValueError):
    """A workflow request the orchestrator refuses."""


# Ordered stages and their dependencies. The pipeline is a linear chain, so each stage
# depends on the one before it; the deps list makes the ordering explicit and validated.
STAGES: list[tuple[str, list[str]]] = [
    ("plan", []),
    ("literature", ["plan"]),
    ("verify", ["literature"]),
    ("pdf", ["verify"]),
    ("evidence", ["pdf"]),
    ("methodology", ["evidence"]),
    ("claim_verify", ["methodology"]),
    ("review", ["claim_verify"]),
    ("quality", ["review"]),
    ("draft", ["quality"]),
]
STAGE_ORDER = [name for name, _ in STAGES]
#: The stage at which the run pauses for user approval before drafting.
APPROVAL_GATE = "review"
DEFAULT_MAX_ATTEMPTS = 2


def _validate_dag(stages: list[tuple[str, list[str]]]) -> None:
    names = {name for name, _ in stages}
    for name, deps in stages:
        for dep in deps:
            if dep not in names:
                raise WorkflowError(f"stage {name!r} depends on unknown stage {dep!r}")


_validate_dag(STAGES)


@dataclass
class StageResult:
    """What one stage produced."""

    stage: str
    ok: bool
    output_path: str = ""
    detail: dict[str, Any] = field(default_factory=dict)
    error: str = ""


class ResearchWorkflow:
    """Orchestrates an end-to-end research pipeline with resume, retry and approval."""

    def __init__(
        self,
        graph: EvidenceGraphService,
        *,
        project_id: str,
        project_root: Path | str,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    ) -> None:
        self.graph = graph
        self.project_id = project_id
        self.root = Path(project_root)
        self.max_attempts = max_attempts
        self._executors: dict[str, Callable[..., StageResult]] = {}
        self._register_executors()

    # ------------------------------------------------------------------ registration
    def _register_executors(self) -> None:
        self._executors = {
            "plan": self._stage_plan,
            "literature": self._stage_literature,
            "verify": self._stage_verify,
            "pdf": self._stage_pdf,
            "evidence": self._stage_evidence,
            "methodology": self._stage_methodology,
            "claim_verify": self._stage_claim_verify,
            "review": self._stage_review,
            "quality": self._stage_quality,
            "draft": self._stage_draft,
        }

    def set_executor(self, stage: str, executor: Callable[..., StageResult]) -> None:
        """Inject a replacement executor for a stage (used for testing / customisation)."""

        if stage not in STAGE_ORDER:
            raise WorkflowError(f"unknown stage: {stage}")
        self._executors[stage] = executor

    # ------------------------------------------------------------------ public
    def start(self, topic: str, *, pdf_path: Path | str | None = None) -> dict[str, Any]:
        """Create a run and execute all stages up to the approval gate."""

        if not (topic or "").strip():
            raise WorkflowError("a research workflow needs a topic")
        self.root.mkdir(parents=True, exist_ok=True)
        run_id = self._create_run(topic)
        self._create_steps(run_id)
        self._set_run_state(run_id, RUN_RUNNING, current_stage=STAGE_ORDER[0])
        self._run_until_gate(run_id, pdf_path=pdf_path)
        return self.get_progress(run_id)

    def resume(self, run_id: str, *, pdf_path: Path | str | None = None) -> dict[str, Any]:
        """Continue a run from where it stopped (after a crash or a retry)."""

        run = self._get_run(run_id)
        if run["state"] in (RUN_COMPLETED, RUN_REJECTED):
            return self.get_progress(run_id)
        if run["state"] == RUN_RUNNING:
            # A run left 'running' has no live orchestrator; resume it from the first
            # non-terminal stage.
            self._set_run_state(run_id, RUN_RUNNING, current_stage=self._next_stage(run_id))
        self._run_until_gate(run_id, pdf_path=pdf_path)
        return self.get_progress(run_id)

    def approve(self, run_id: str, decision: str, *, decided_by: str = "user") -> dict[str, Any]:
        """Record a user approval decision at the gate and, if approved, run the draft."""

        if decision not in ("approve", "reject"):
            raise WorkflowError(f"unknown approval decision: {decision}")
        run = self._get_run(run_id)
        if run["state"] != RUN_WAITING_APPROVAL:
            raise WorkflowError(f"run {run_id} is not waiting for approval (state={run['state']})")
        self._record_approval(run_id, APPROVAL_GATE, decision, decided_by)
        if decision == "reject":
            self._set_run_state(run_id, RUN_REJECTED, finished=True)
            return self.get_progress(run_id)
        # After approval, run the stages that follow the gate (quality, then draft).
        next_stage = STAGE_ORDER[STAGE_ORDER.index(APPROVAL_GATE) + 1]
        self._set_run_state(run_id, RUN_RUNNING, current_stage=next_stage)
        self._run_stage_chain(run_id, from_stage=next_stage, pdf_path=None)
        return self.get_progress(run_id)

    def get_progress(self, run_id: str) -> dict[str, Any]:
        run = self._get_run(run_id)
        steps = self._list_steps(run_id)
        return {
            "runId": run["run_id"],
            "projectId": run["project_id"],
            "topic": run["topic"],
            "state": run["state"],
            "currentStage": run["current_stage"],
            "createdAt": run["created_at"],
            "finishedAt": run["finished_at"],
            "steps": [
                {
                    "stage": s["stage"],
                    "state": s["state"],
                    "attempts": s["attempts"],
                    "outputPath": s["output_path"],
                    "error": s["error"],
                }
                for s in steps
            ],
        }

    def list_runs(self) -> list[dict[str, Any]]:
        conn = self.graph._conn()
        rows = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM workflow_runs WHERE project_id=? ORDER BY created_at, run_id",
                (self.project_id,),
            )
        ]
        return [
            {
                "runId": r["run_id"],
                "topic": r["topic"],
                "state": r["state"],
                "currentStage": r["current_stage"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]

    # ------------------------------------------------------------------ execution
    def _run_until_gate(self, run_id: str, *, pdf_path: Path | str | None) -> None:
        """Run every stage up to and including the approval gate."""

        self._run_stage_chain(run_id, from_stage=STAGE_ORDER[0], until_stage=APPROVAL_GATE,
                              pdf_path=pdf_path)
        if self._step_state(run_id, APPROVAL_GATE) == COMPLETED:
            self._set_run_state(run_id, RUN_WAITING_APPROVAL, current_stage=APPROVAL_GATE)

    def _run_stage_chain(
        self, run_id: str, *, from_stage: str, pdf_path, until_stage: str | None = None
    ) -> None:
        """Run stages in STAGE_ORDER order from ``from_stage`` up to ``until_stage`` (inclusive).

        Ordering is by position in :data:`STAGE_ORDER`, not by string comparison. A stage that
        is already COMPLETED/SKIPPED is never re-run (resume). A failed stage stops the chain and
        marks the run failed; downstream stages stay pending.
        """

        start_idx = STAGE_ORDER.index(from_stage)
        end_idx = STAGE_ORDER.index(until_stage) if until_stage else len(STAGE_ORDER) - 1
        for idx in range(start_idx, end_idx + 1):
            stage = STAGE_ORDER[idx]
            if self._step_state(run_id, stage) in (COMPLETED, SKIPPED):
                # Resume: a stage that already finished is never re-run.
                continue
            self._set_run_state(run_id, RUN_RUNNING, current_stage=stage)
            if not self._run_stage(run_id, stage, pdf_path=pdf_path):
                # A failed stage stops the pipeline; downstream stages stay pending.
                self._set_run_state(run_id, RUN_FAILED, current_stage=stage)
                return
        if self._run_state(run_id) != RUN_FAILED:
            if self._step_state(run_id, STAGE_ORDER[-1]) == COMPLETED:
                self._set_run_state(run_id, RUN_COMPLETED, finished=True)

    def _run_stage(self, run_id: str, stage: str, *, pdf_path) -> bool:
        """Execute one stage with retry. Returns True on completion, False on final failure."""

        self._set_step(run_id, stage, state=RUNNING, started_at=_now())
        executor = self._executors[stage]
        last_error = ""
        for attempt in range(1, self.max_attempts + 1):
            self._bump_attempts(run_id, stage)
            try:
                result: StageResult = executor(
                    topic=self._topic(run_id), pdf_path=pdf_path, run_id=run_id
                )
            except Exception as error:  # noqa: BLE001 - a stage failure is captured, not raised
                _log.debug("suppressed exception at %s:%d: %s", __name__, 268, sys.exc_info()[1])
                last_error = f"{type(error).__name__}: {error}"
                self._set_step(run_id, stage, error=last_error)
                if attempt < self.max_attempts:
                    time.sleep(0.01 * attempt)
                    continue
                self._set_step(run_id, stage, state=FAILED, finished_at=_now(), error=last_error)
                return False
            if result.ok:
                self._set_step(
                    run_id, stage, state=COMPLETED, finished_at=_now(),
                    output_path=result.output_path, error="",
                )
                return True
            last_error = result.error or f"stage {stage} returned not ok"
            self._set_step(run_id, stage, error=last_error)
            if attempt < self.max_attempts:
                time.sleep(0.01 * attempt)
                continue
        self._set_step(run_id, stage, state=FAILED, finished_at=_now(), error=last_error)
        return False

    # ------------------------------------------------------------------ stage executors
    def _stage_plan(self, *, topic, pdf_path, run_id) -> StageResult:
        plan = {
            "topic": topic,
            "researchDirection": f"Investigate: {topic}",
            "stages": STAGE_ORDER,
        }
        path = self._write_output(run_id, "plan", "research_plan.json", plan)
        return StageResult("plan", True, output_path=path, detail={"stages": len(STAGE_ORDER)})

    def _stage_literature(self, *, topic, pdf_path, run_id) -> StageResult:
        # Real retrieval against the Crossref client. A network failure is an honest stage
        # failure (the run stops); we never substitute fabricated sources.
        from runtime.thesis.literature import Crossref

        provider = Crossref(timeout=20)
        works = provider.search(topic, limit=5)
        sources = [
            {
                "title": w.title,
                "authors": [a.name for a in w.authors],
                "year": w.year,
                "doi": w.doi,
                "url": w.url,
            }
            for w in works
        ]
        path = self._write_output(run_id, "literature", "literature.json", {"topic": topic, "sources": sources})
        return StageResult("literature", True, output_path=path, detail={"sources": len(sources)})

    def _stage_verify(self, *, topic, pdf_path, run_id) -> StageResult:
        # Verify any DOI sources found in the literature stage against the real registries.
        from runtime.thesis.literature_verify import LiteratureVerifier
        from runtime.thesis.literature import Crossref, OpenAlex

        literature = self._read_output(run_id, "literature", "literature.json")
        verifier = LiteratureVerifier([Crossref(timeout=20), OpenAlex(timeout=20)])
        results = []
        for source in literature.get("sources", []):
            if not source.get("doi"):
                continue
            result = verifier.verify(
                doi=source["doi"], title=source.get("title", ""),
                authors=source.get("authors", []), year=source.get("year"),
            )
            results.append({"doi": source["doi"], "outcome": result.outcome, "reason": result.reason})
        path = self._write_output(run_id, "verify", "verification.json", {"results": results})
        return StageResult("verify", True, output_path=path, detail={"verified": len(results)})

    def _stage_pdf(self, *, topic, pdf_path, run_id) -> StageResult:
        # Parse a real supplied PDF and extract grounded evidence into the graph.
        if not pdf_path:
            # No PDF supplied: record an honest, explicit empty result rather than fabricating.
            path = self._write_output(run_id, "pdf", "pdf.json", {"note": "no pdf supplied", "pages": 0})
            return StageResult("pdf", True, output_path=path, detail={"pages": 0})
        from runtime.thesis.pdf_extractor import PDFEvidenceExtractor, analyze_document

        analysis = analyze_document(Path(pdf_path))
        extractor = PDFEvidenceExtractor(self.graph, project_id=self.project_id)
        evidence_count = 0
        for page in analysis.pages:
            for line in (page.text or "").splitlines():
                text = line.strip()
                if len(text) >= 8:
                    extractor.import_evidence(analysis, page_number=page.page_number, text=text)
                    evidence_count += 1
        path = self._write_output(
            run_id, "pdf", "pdf.json",
            {"pages": len(analysis.pages), "evidence": evidence_count,
             "documentSha256": analysis.meta.sha256},
        )
        return StageResult("pdf", True, output_path=path, detail={"pages": len(analysis.pages), "evidence": evidence_count})

    def _stage_evidence(self, *, topic, pdf_path, run_id) -> StageResult:
        # The Evidence Graph is the durable evidence layer; report what is actually stored.
        claims = self.graph.list_claims(self.project_id)
        evidence = self.graph.list_evidence(self.project_id)
        path = self._write_output(
            run_id, "evidence", "evidence.json",
            {"claims": len(claims), "evidence": len(evidence)},
        )
        return StageResult("evidence", True, output_path=path, detail={"claims": len(claims), "evidence": len(evidence)})

    def _stage_methodology(self, *, topic, pdf_path, run_id) -> StageResult:
        # Derive a research methodology deterministically from the claims under investigation.
        claims = self.graph.list_claims(self.project_id)
        methodology = {
            "topic": topic,
            "researchQuestions": [c["text"] for c in claims][:10],
            "approach": "evidence-grounded, claim-verified analysis",
        }
        path = self._write_output(run_id, "methodology", "methodology.json", methodology)
        return StageResult("methodology", True, output_path=path, detail={"questions": len(claims)})

    def _stage_claim_verify(self, *, topic, pdf_path, run_id) -> StageResult:
        from runtime.thesis.claim_verifier import ClaimVerificationService

        service = ClaimVerificationService(self.graph)
        verified = 0
        for claim in self.graph.list_claims(self.project_id):
            for evidence in self.graph.get_claim_graph(self.project_id, claim["claim_id"])["evidence"]:
                service.verify(self.project_id, claim["claim_id"], evidence["evidence_id"], record=True)
                verified += 1
        path = self._write_output(run_id, "claim_verify", "claim_verification.json", {"verified": verified})
        return StageResult("claim_verify", True, output_path=path, detail={"verified": verified})

    def _stage_review(self, *, topic, pdf_path, run_id) -> StageResult:
        from runtime.thesis.review_engine import ReviewEngine

        report = ReviewEngine(self.graph).review(self.project_id, "paper.md")
        path = self._write_output(
            run_id, "review", "review.json",
            {"findings": report["findingCount"], "conflicts": report["conflictCount"],
             "dimensions": report["dimensions"]},
        )
        return StageResult("review", True, output_path=path, detail={"findings": report["findingCount"]})

    def _stage_quality(self, *, topic, pdf_path, run_id) -> StageResult:
        from runtime.thesis.quality_evaluator import QualityEvaluator

        report = QualityEvaluator(self.graph).evaluate(self.project_id, "paper.md")
        path = self._write_output(
            run_id, "quality", "quality.json",
            {"overallRisk": report["overallRisk"], "computableScore": report["computableScore"],
             "requiresAssessment": report["requiresAssessment"]},
        )
        return StageResult("quality", True, output_path=path,
                           detail={"overallRisk": report["overallRisk"]})

    def _stage_draft(self, *, topic, pdf_path, run_id) -> StageResult:
        # Deterministic assembly of a structured draft from verified claims, their evidence
        # quotes, and the review outcome. Full, polished prose generation requires a model,
        # which is environment-blocked; this stage is honest about that rather than faking it.
        sections = []
        for claim in self.graph.list_claims(self.project_id):
            graph = self.graph.get_claim_graph(self.project_id, claim["claim_id"])
            evidence = graph["evidence"]
            if not evidence:
                continue
            block = [f"## Claim: {claim['text']}"]
            for ev in evidence:
                sources = ev.get("sources") or [{}]
                block.append(
                    f"- Evidence: \"{ev.get('quote', '')}\" (source {sources[0].get('source_id', '')})"
                )
            sections.append("\n".join(block))
        draft = {
            "topic": topic,
            "note": "Deterministic assembly from verified claims and evidence. Full prose "
                    "generation requires a model (environment-blocked).",
            "sections": sections,
        }
        path = self._write_output(run_id, "draft", "draft.md", draft)
        return StageResult("draft", True, output_path=path, detail={"sections": len(sections)})

    # ------------------------------------------------------------------ persistence
    def _create_run(self, topic: str) -> str:
        import uuid

        run_id = f"wf_{uuid.uuid4().hex[:12]}"
        conn = self.graph._conn()
        conn.execute(
            "INSERT INTO workflow_runs"
            " (run_id, project_id, topic, state, current_stage, created_at) VALUES (?,?,?,?,?,?)",
            (run_id, self.project_id, topic, RUN_PENDING, "", _now()),
        )
        conn.commit()
        return run_id

    def _create_steps(self, run_id: str) -> None:
        conn = self.graph._conn()
        for stage, _ in STAGES:
            conn.execute(
                "INSERT INTO workflow_steps"
                " (step_id, run_id, project_id, stage, state) VALUES (?,?,?,?,?)",
                (f"{run_id}:{stage}", run_id, self.project_id, stage, PENDING),
            )
        conn.commit()

    def _set_run_state(self, run_id: str, state: str, *, current_stage: str = "", finished: bool = False) -> None:
        conn = self.graph._conn()
        finished_at = _now() if (finished or state in (RUN_COMPLETED, RUN_REJECTED, RUN_FAILED)) else ""
        conn.execute(
            "UPDATE workflow_runs SET state=?, current_stage=?, finished_at=? WHERE project_id=? AND run_id=?",
            (state, current_stage, finished_at, self.project_id, run_id),
        )
        conn.commit()

    def _set_step(self, run_id: str, stage: str, **fields: Any) -> None:
        conn = self.graph._conn()
        allowed = {"state", "attempts", "output_path", "error", "started_at", "finished_at"}
        cols = [k for k in fields if k in allowed]
        if not cols:
            return
        assignments = ", ".join(f"{col}=?" for col in cols)
        conn.execute(
            f"UPDATE workflow_steps SET {assignments} WHERE project_id=? AND run_id=? AND stage=?",
            (*[fields[c] for c in cols], self.project_id, run_id, stage),
        )
        conn.commit()

    def _bump_attempts(self, run_id: str, stage: str) -> None:
        conn = self.graph._conn()
        conn.execute(
            "UPDATE workflow_steps SET attempts=attempts+1 WHERE project_id=? AND run_id=? AND stage=?",
            (self.project_id, run_id, stage),
        )
        conn.commit()

    def _record_approval(self, run_id: str, stage: str, decision: str, decided_by: str) -> None:
        import uuid

        conn = self.graph._conn()
        conn.execute(
            "INSERT INTO workflow_approvals"
            " (approval_id, run_id, project_id, stage, decision, decided_by, created_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (f"apr_{uuid.uuid4().hex[:12]}", run_id, self.project_id, stage, decision, decided_by, _now()),
        )
        conn.commit()

    def _get_run(self, run_id: str) -> dict[str, Any]:
        row = self.graph._conn().execute(
            "SELECT * FROM workflow_runs WHERE project_id=? AND run_id=?",
            (self.project_id, run_id),
        ).fetchone()
        if row is None:
            raise WorkflowError(f"unknown workflow run: {run_id}")
        return dict(row)

    def _run_state(self, run_id: str) -> str:
        return self._get_run(run_id)["state"]

    def _step_state(self, run_id: str, stage: str) -> str:
        row = self.graph._conn().execute(
            "SELECT state FROM workflow_steps WHERE project_id=? AND run_id=? AND stage=?",
            (self.project_id, run_id, stage),
        ).fetchone()
        return row["state"] if row else PENDING

    def _next_stage(self, run_id: str) -> str:
        for stage in STAGE_ORDER:
            if self._step_state(run_id, stage) not in (COMPLETED, SKIPPED):
                return stage
        return STAGE_ORDER[-1]

    def _list_steps(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.graph._conn().execute(
            "SELECT * FROM workflow_steps WHERE project_id=? AND run_id=? ORDER BY rowid",
            (self.project_id, run_id),
        ).fetchall()
        return [dict(row) for row in rows]

    def _topic(self, run_id: str) -> str:
        return self._get_run(run_id)["topic"]

    def _output_dir(self, run_id: str, stage: str) -> Path:
        target = self.root / "workflows" / run_id / stage
        target.mkdir(parents=True, exist_ok=True)
        return target

    def _write_output(self, run_id: str, stage: str, filename: str, payload: Any) -> str:
        path = self._output_dir(run_id, stage) / filename
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path)

    def _read_output(self, run_id: str, stage: str, filename: str) -> dict[str, Any]:
        path = self._output_dir(run_id, stage) / filename
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}


__all__ = [
    "STAGES", "STAGE_ORDER", "APPROVAL_GATE",
    "PENDING", "RUNNING", "COMPLETED", "FAILED", "WAITING_APPROVAL", "SKIPPED",
    "RUN_PENDING", "RUN_RUNNING", "RUN_WAITING_APPROVAL", "RUN_COMPLETED", "RUN_FAILED", "RUN_REJECTED",
    "WorkflowError", "StageResult", "ResearchWorkflow",
]
