"""RC6.6: research paper quality evaluation engine.

Scores a paper across ten dimensions. Every score that can be computed from the Evidence Graph
is produced by an explicit, deterministic rule and is bound to the real claims/sources/evidence
it was computed from. Dimensions that cannot be judged from graph data -- research novelty and
limitation disclosure, which depend on reading the prose -- are reported as ``REQUIRES_ASSESSMENT``
and listed for human confirmation rather than being scored or folded into an invented total.

The overall number is explicitly an **aggregate over the computable dimensions only**; it is
never presented as a full scientific evaluation. This module introduces no model call: quality
is rule- and evidence-based, exactly as the acceptance criteria require.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from runtime.thesis.evidence_graph import EvidenceGraphService, _now

# ---- dimensions ------------------------------------------------------------
LITERATURE_QUALITY = "literature_quality"
CITATION_COMPLETENESS = "citation_completeness"
EVIDENCE_COVERAGE = "evidence_coverage"
CLAIM_SUPPORT_RATE = "claim_support_rate"
METHOD_REASONABLENESS = "method_reasonableness"
DATA_CONSISTENCY = "data_consistency"
ARGUMENT_LOGIC = "argument_logic"
SCHOLARLY_STANDARDS = "scholarly_standards"
RESEARCH_NOVELTY = "research_novelty"
LIMITATION_DISCLOSURE = "limitation_disclosure"

#: Dimensions that cannot be derived from the graph and must be assessed by a human/model.
REQUIRES_ASSESSMENT = "REQUIRES_ASSESSMENT"

ALL_DIMENSIONS = (
    LITERATURE_QUALITY,
    CITATION_COMPLETENESS,
    EVIDENCE_COVERAGE,
    CLAIM_SUPPORT_RATE,
    METHOD_REASONABLENESS,
    DATA_CONSISTENCY,
    ARGUMENT_LOGIC,
    SCHOLARLY_STANDARDS,
    RESEARCH_NOVELTY,
    LIMITATION_DISCLOSURE,
)

# ---- risk -----------------------------------------------------------------
HIGH = "high"
MEDIUM = "medium"
LOW = "low"
UNKNOWN = "unknown"


class QualityEvaluationError(ValueError):
    """A quality evaluation the engine refuses."""


def _risk_for(score: float) -> str:
    if score < 50:
        return HIGH
    if score < 75:
        return MEDIUM
    return LOW


@dataclass
class DimensionScore:
    """One dimension's score, rule basis and evidence references."""

    dimension: str
    score: float | None
    max_score: float = 100.0
    basis: str = ""
    evidence_refs: list[str] = field(default_factory=list)
    risk: str = UNKNOWN
    note: str = ""

    @property
    def requires_assessment(self) -> bool:
        return self.score is None


class QualityEvaluator:
    """Deterministic, evidence-backed research quality evaluation over the Evidence Graph."""

    def __init__(self, graph: EvidenceGraphService, store: Any = None) -> None:
        self.graph = graph
        self.store = store

    # ------------------------------------------------------------------ public
    def evaluate(self, project_id: str, paper_ref: str = "") -> dict[str, Any]:
        """Compute per-dimension scores and persist them as one append-only run."""

        conn = self.graph._conn()
        claims = self.graph.list_claims(project_id)
        sources = self.graph.list_sources(project_id)
        claim_verifications = self.graph.list_claim_verifications(project_id)
        review_findings = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM review_findings WHERE project_id=? ORDER BY created_at, finding_id",
                (project_id,),
            )
        ]

        scores = self._compute_scores(
            project_id, claims, sources, claim_verifications, review_findings
        )

        computable = [s for s in scores if not s.requires_assessment]
        if computable:
            overall = sum(s.score for s in computable) / len(computable)
            overall_risk = _risk_for(overall)
        else:
            overall = None
            overall_risk = UNKNOWN

        run_id = self._persist(project_id, paper_ref, scores, overall, overall_risk)
        report = self.get_evaluation(project_id, run_id)
        return report

    def get_evaluation(self, project_id: str, run_id: str) -> dict[str, Any]:
        conn = self.graph._conn()
        run = conn.execute(
            "SELECT * FROM quality_runs WHERE project_id=? AND run_id=?",
            (project_id, run_id),
        ).fetchone()
        if run is None:
            raise QualityEvaluationError(f"unknown quality run: {run_id}")
        run_row = dict(run)
        rows = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM quality_scores WHERE project_id=? AND run_id=?"
                " ORDER BY dimension",
                (project_id, run_id),
            )
        ]
        dimensions = []
        for row in rows:
            try:
                refs = json.loads(row.get("evidence_refs") or "[]")
            except json.JSONDecodeError:
                refs = []
            score = row.get("score")
            dimensions.append(
                {
                    "dimension": row["dimension"],
                    "score": score,
                    "maxScore": row["max_score"],
                    "basis": row["basis"],
                    "evidenceRefs": refs,
                    "risk": row["risk"],
                    "note": row["note"],
                }
            )
        requires = [d["dimension"] for d in dimensions if d["score"] is None]
        return {
            "runId": run_row["run_id"],
            "projectId": run_row["project_id"],
            "paperRef": run_row["paper_ref"],
            "overallRisk": run_row["overall_risk"],
            "computableScore": run_row["computable_score"],
            "dimensionCount": run_row["dimension_count"],
            "createdAt": run_row["created_at"],
            "dimensions": dimensions,
            "requiresAssessment": requires,
            "improvementSuggestions": self._suggestions(dimensions),
        }

    def list_evaluations(self, project_id: str) -> list[dict[str, Any]]:
        conn = self.graph._conn()
        runs = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM quality_runs WHERE project_id=? ORDER BY created_at, run_id",
                (project_id,),
            )
        ]
        return [
            {
                "runId": r["run_id"],
                "paperRef": r["paper_ref"],
                "overallRisk": r["overall_risk"],
                "computableScore": r["computable_score"],
                "dimensionCount": r["dimension_count"],
                "createdAt": r["created_at"],
            }
            for r in runs
        ]

    # ------------------------------------------------------------------ scoring
    def _compute_scores(
        self,
        project_id: str,
        claims: list[dict[str, Any]],
        sources: list[dict[str, Any]],
        claim_verifications: list[dict[str, Any]],
        review_findings: list[dict[str, Any]],
    ) -> list[DimensionScore]:
        conn = self.graph._conn()

        # Per-claim evidence + citation counts.
        evidence_by_claim = self._evidence_by_claim(project_id, conn)
        citation_claim_ids = {
            row["claim_id"]
            for row in conn.execute(
                "SELECT DISTINCT claim_id FROM evidence_citations WHERE project_id=?",
                (project_id,),
            )
        }

        claim_ids = [c["claim_id"] for c in claims]

        # Literature quality: share of DOI-bearing sources that are registry-verified.
        with_doi = [s for s in sources if str(s.get("doi") or "").strip()]
        verified = [s for s in with_doi if str(s.get("doi_verification") or "") == "verified"]
        if with_doi:
            literature = DimensionScore(
                LITERATURE_QUALITY,
                100.0 * len(verified) / len(with_doi),
                basis=f"{len(verified)}/{len(with_doi)} DOI sources registry-verified",
                evidence_refs=[s["source_id"] for s in verified][:20],
            )
        else:
            literature = DimensionScore(
                LITERATURE_QUALITY, None, basis="no DOI-bearing sources to verify",
                note="no DOI sources",
            )
        literature.risk = _risk_for(literature.score) if literature.score is not None else UNKNOWN

        # Citation completeness: share of claims that carry a citation.
        if claim_ids:
            cited = [cid for cid in claim_ids if cid in citation_claim_ids]
            citation = DimensionScore(
                CITATION_COMPLETENESS,
                100.0 * len(cited) / len(claim_ids),
                basis=f"{len(cited)}/{len(claim_ids)} claims have a citation",
                evidence_refs=cited[:20],
            )
        else:
            citation = DimensionScore(
                CITATION_COMPLETENESS, None, basis="no claims to assess citations against",
                note="no claims",
            )
        citation.risk = _risk_for(citation.score) if citation.score is not None else UNKNOWN

        # Evidence coverage: share of claims that have linked evidence.
        if claim_ids:
            with_ev = [cid for cid in claim_ids if evidence_by_claim.get(cid)]
            coverage = DimensionScore(
                EVIDENCE_COVERAGE,
                100.0 * len(with_ev) / len(claim_ids),
                basis=f"{len(with_ev)}/{len(claim_ids)} claims have evidence",
                evidence_refs=with_ev[:20],
            )
        else:
            coverage = DimensionScore(
                EVIDENCE_COVERAGE, None, basis="no claims to assess coverage", note="no claims",
            )
        coverage.risk = _risk_for(coverage.score) if coverage.score is not None else UNKNOWN

        # Claim support rate: share of judged claims whose best verdict is SUPPORTS.
        verdicts_by_claim = self._verdicts_by_claim(claim_verifications)
        judged = [cid for cid in claim_ids if verdicts_by_claim.get(cid)]
        supported = [
            cid for cid in judged if verdicts_by_claim[cid].get("SUPPORTS", 0) > 0
        ]
        if judged:
            support = DimensionScore(
                CLAIM_SUPPORT_RATE,
                100.0 * len(supported) / len(judged),
                basis=f"{len(supported)}/{len(judged)} judged claims are SUPPORTS",
                evidence_refs=supported[:20],
            )
        else:
            support = DimensionScore(
                CLAIM_SUPPORT_RATE, None, basis="no claim verifications recorded",
                note="run RC6.4 claim verification first",
            )
        support.risk = _risk_for(support.score) if support.score is not None else UNKNOWN

        # Method reasonableness: 100 minus 20 per major methodology finding.
        method_findings = [
            f for f in review_findings
            if f["reviewer"] == "methodology-reviewer" and f["severity"] in ("major", "critical")
        ]
        method = DimensionScore(
            METHOD_REASONABLENESS,
            max(0.0, 100.0 - 20.0 * len(method_findings)),
            basis=f"{len(method_findings)} major/critical methodology findings",
            evidence_refs=[f["claim_id"] for f in method_findings if f["claim_id"]][:20],
        )
        method.risk = _risk_for(method.score)

        # Data consistency: 100 minus 30 per critical data finding.
        data_findings = [
            f for f in review_findings
            if f["reviewer"] == "data-reviewer" and f["severity"] == "critical"
        ]
        data = DimensionScore(
            DATA_CONSISTENCY,
            max(0.0, 100.0 - 30.0 * len(data_findings)),
            basis=f"{len(data_findings)} critical data inconsistencies",
            evidence_refs=[f["claim_id"] for f in data_findings if f["claim_id"]][:20],
        )
        data.risk = _risk_for(data.score)

        # Argument logic: weighted coverage + support (if both computable).
        if coverage.score is not None and support.score is not None:
            logic = DimensionScore(
                ARGUMENT_LOGIC,
                0.6 * coverage.score + 0.4 * support.score,
                basis="0.6 x evidence coverage + 0.4 x claim support rate",
                evidence_refs=(coverage.evidence_refs + support.evidence_refs)[:20],
            )
        else:
            logic = DimensionScore(
                ARGUMENT_LOGIC, None,
                basis="evidence coverage and claim support not both computable",
                note="requires coverage and support",
            )
        logic.risk = _risk_for(logic.score) if logic.score is not None else UNKNOWN

        # Scholarly standards: average of citation completeness and literature quality.
        standards_parts = [s.score for s in (citation, literature) if s.score is not None]
        if standards_parts:
            standards = DimensionScore(
                SCHOLARLY_STANDARDS,
                sum(standards_parts) / len(standards_parts),
                basis="average of citation completeness and literature quality",
                evidence_refs=(citation.evidence_refs + literature.evidence_refs)[:20],
            )
        else:
            standards = DimensionScore(
                SCHOLARLY_STANDARDS, None,
                basis="citation completeness and literature quality not computable",
                note="requires citations and verified sources",
            )
        standards.risk = _risk_for(standards.score) if standards.score is not None else UNKNOWN

        # These two depend on the prose and are never invented.
        novelty = DimensionScore(
            RESEARCH_NOVELTY, None,
            basis="novelty requires reading the paper prose; not derivable from the graph",
            note=REQUIRES_ASSESSMENT,
        )
        limitations = DimensionScore(
            LIMITATION_DISCLOSURE, None,
            basis="limitation disclosure requires reading the paper prose; not derivable from the graph",
            note=REQUIRES_ASSESSMENT,
        )

        return [
            literature, citation, coverage, support, method, data,
            logic, standards, novelty, limitations,
        ]

    # ------------------------------------------------------------------ helpers
    def _evidence_by_claim(self, project_id: str, conn) -> dict[str, list[str]]:
        rows = conn.execute(
            "SELECT claim_id, evidence_id FROM evidence_claim_evidence WHERE project_id=?",
            (project_id,),
        ).fetchall()
        out: dict[str, list[str]] = {}
        for row in rows:
            out.setdefault(row["claim_id"], []).append(row["evidence_id"])
        return out

    def _verdicts_by_claim(self, claim_verifications: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        for verification in claim_verifications:
            claim_id = verification.get("claim_id")
            result = verification.get("result")
            if claim_id and result:
                out.setdefault(claim_id, {})
                out[claim_id][result] = out[claim_id].get(result, 0) + 1
        return out

    def _suggestions(self, dimensions: list[dict[str, Any]]) -> list[str]:
        suggestions: list[str] = []
        for dim in dimensions:
            if dim["score"] is None:
                suggestions.append(
                    f"{dim['dimension']}: requires human assessment ({dim['note']})"
                )
            elif dim["risk"] in (HIGH, MEDIUM):
                suggestions.append(
                    f"{dim['dimension']}: score {dim['score']:.1f} ({dim['risk']}) - "
                    f"review the {dim['dimension']} dimension"
                )
        return suggestions

    # ------------------------------------------------------------------ persistence
    def _persist(
        self,
        project_id: str,
        paper_ref: str,
        scores: list[DimensionScore],
        overall: float | None,
        overall_risk: str,
    ) -> str:
        import uuid

        run_id = f"qlt_{uuid.uuid4().hex[:12]}"
        with self.graph.transaction():
            conn = self.graph._conn()
            conn.execute(
                "INSERT INTO quality_runs"
                " (run_id, project_id, paper_ref, overall_risk, computable_score,"
                "  dimension_count, created_at) VALUES (?,?,?,?,?,?,?)",
                (
                    run_id, project_id, paper_ref, overall_risk, overall,
                    len(scores), _now(),
                ),
            )
            for score in scores:
                conn.execute(
                    "INSERT INTO quality_scores"
                    " (score_id, run_id, project_id, dimension, score, max_score,"
                    "  basis, evidence_refs, risk, note, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        f"qs_{uuid.uuid4().hex[:12]}", run_id, project_id, score.dimension,
                        score.score, score.max_score, score.basis,
                        json.dumps(score.evidence_refs, ensure_ascii=False),
                        score.risk, score.note, _now(),
                    ),
                )
        return run_id


__all__ = [
    "LITERATURE_QUALITY", "CITATION_COMPLETENESS", "EVIDENCE_COVERAGE",
    "CLAIM_SUPPORT_RATE", "METHOD_REASONABLENESS", "DATA_CONSISTENCY",
    "ARGUMENT_LOGIC", "SCHOLARLY_STANDARDS", "RESEARCH_NOVELTY",
    "LIMITATION_DISCLOSURE", "ALL_DIMENSIONS", "REQUIRES_ASSESSMENT",
    "HIGH", "MEDIUM", "LOW", "UNKNOWN",
    "QualityEvaluationError", "DimensionScore", "QualityEvaluator",
]
