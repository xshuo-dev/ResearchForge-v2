"""RC18: thesis quality gate.

Runs a deterministic gate over the thesis draft and records the verdict as an append-only
run. The gate is deliberately rule-based: a model's self-declared quality never becomes a
gate verdict, and an empty draft never passes.

Rules (all computed from stored rows, no model call):

* every recorded claim must carry at least one source (``unsupported`` blocks);
* a claim flagged ``simulated`` can never pass (it is reported for rework);
* a source must carry a locator (page, locator string or quote) or it is a locator gap;
* when ``require_verified_citations`` is set, every stored work must be registry-verified;
* a ``mismatch`` citation verdict always blocks;
* chapters with an empty body count as unfinished and need revision;
* when an RC6.6 quality evaluator is supplied, its computable score is compared with
  ``min_quality_score`` (default 3.0 of 5) when the caller passes one.

Verdicts: ``PASS`` | ``NEEDS_REVISION`` | ``BLOCKED``.
"""

from __future__ import annotations
import logging
import sys

import hashlib
import json
import uuid
from typing import Any, Callable

KIND_WORK = "work"
KIND_CLAIM = "claim"

PASS = "PASS"
NEEDS_REVISION = "NEEDS_REVISION"
BLOCKED = "BLOCKED"
VERDICTS = frozenset({PASS, NEEDS_REVISION, BLOCKED})

DEFAULT_MIN_QUALITY = 3.0



_log = logging.getLogger(__name__)
class QualityGateError(ValueError):
    """A gate request the layer refuses."""


class QualityGateService:
    def __init__(
        self,
        store: Any,
        *,
        evaluator: Callable[[str, str], dict[str, Any]] | None = None,
    ) -> None:
        self.store = store
        self._evaluator = evaluator

    # ------------------------------------------------------------------ helpers
    def _citation_summary(self, project_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        works = [item["body"] for item in self.store.list_thesis_documents(project_id, KIND_WORK)]
        verified = [w for w in works if str(w.get("verification") or "") == "verified"]
        mismatch = [w for w in works if str(w.get("verification") or "") == "mismatch"]
        without_doi = [w for w in works if not str(w.get("doi") or "").strip()]
        summary = {
            "total": len(works),
            "verified": len(verified),
            "unverified": len(works) - len(verified) - len(mismatch),
            "mismatch": len(mismatch),
            "withoutDoi": len(without_doi),
        }
        rework: list[dict[str, Any]] = []
        for work in mismatch:
            rework.append(
                {
                    "kind": "citation_mismatch",
                    "target": str(work.get("doi") or work.get("title") or ""),
                    "reason": str(work.get("verificationNote") or "registry metadata mismatch"),
                }
            )
        return summary, rework

    def _claim_summary(self, project_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        claims = [item["body"] for item in self.store.list_thesis_documents(project_id, KIND_CLAIM)]
        by_status = {"supported": 0, "partial": 0, "unsupported": 0, "simulated": 0}
        no_source: list[dict[str, Any]] = []
        simulated: list[dict[str, Any]] = []
        locator_gaps: list[dict[str, Any]] = []
        for claim in claims:
            status = str(claim.get("status") or "")
            if status in by_status:
                by_status[status] += 1
            sources = claim.get("sources") or []
            if not sources:
                no_source.append(claim)
            if claim.get("simulated"):
                simulated.append(claim)
            for source in sources:
                if not (
                    source.get("page")
                    or str(source.get("locator") or "").strip()
                    or str(source.get("quote") or "").strip()
                ):
                    locator_gaps.append({"claim": claim, "source": source})
        summary = {
            "total": len(claims),
            "byStatus": by_status,
            "withoutSource": len(no_source),
            "simulated": len(simulated),
            "locatorGaps": len(locator_gaps),
        }
        rework: list[dict[str, Any]] = []
        for claim in no_source:
            rework.append(
                {
                    "kind": "claim_without_source",
                    "target": str(claim.get("claimId") or ""),
                    "reason": "the claim carries no source",
                }
            )
        for claim in simulated:
            rework.append(
                {
                    "kind": "simulated_claim",
                    "target": str(claim.get("claimId") or ""),
                    "reason": "simulated data can never pass the gate",
                }
            )
        for gap in locator_gaps:
            rework.append(
                {
                    "kind": "locator_gap",
                    "target": str(gap["claim"].get("claimId") or ""),
                    "reason": "a source has no page, locator or quote",
                }
            )
        return summary, rework

    def _chapter_summary(self, project_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        chapters = self.store.list_thesis_chapters(project_id)
        empty = [c for c in chapters if not str(c.get("body") or "").strip()]
        summary = {"total": len(chapters), "empty": len(empty)}
        rework = [
            {
                "kind": "empty_chapter",
                "target": str(chapter.get("chapter_id") or ""),
                "reason": "the chapter body is empty",
            }
            for chapter in empty
        ]
        return summary, rework

    # ------------------------------------------------------------------ gate
    def run(
        self,
        project_id: str,
        *,
        paper_ref: str = "",
        require_verified_citations: bool = False,
        min_quality_score: float | None = None,
        created_by: str = "",
    ) -> dict[str, Any]:
        if self.store.get_thesis_project(project_id) is None:
            raise QualityGateError(f"no thesis workspace for project {project_id}")

        citation_summary, citation_rework = self._citation_summary(project_id)
        claim_summary, claim_rework = self._claim_summary(project_id)
        chapter_summary, chapter_rework = self._chapter_summary(project_id)

        quality: dict[str, Any] | None = None
        quality_run_id = ""
        if self._evaluator is not None:
            try:
                evaluated = self._evaluator(project_id, paper_ref)
            except Exception:  # noqa: BLE001 - the gate must not fail because scoring failed
                _log.debug("suppressed exception at %s:%d: %s", __name__, 169, sys.exc_info()[1])
                evaluated = None
            if isinstance(evaluated, dict):
                quality = evaluated
                quality_run_id = str(evaluated.get("runId") or "")

        reasons: list[dict[str, Any]] = []
        blocking = False
        needs_revision = False

        if citation_summary["mismatch"]:
            blocking = True
            reasons.append(
                {
                    "code": "citation_mismatch",
                    "detail": f"{citation_summary['mismatch']} work(s) conflict with the registry",
                }
            )
        if require_verified_citations and citation_summary["unverified"]:
            blocking = True
            reasons.append(
                {
                    "code": "unverified_citations",
                    "detail": f"{citation_summary['unverified']} work(s) are not registry-verified",
                }
            )
        if claim_summary["withoutSource"]:
            blocking = True
            reasons.append(
                {
                    "code": "claim_without_source",
                    "detail": f"{claim_summary['withoutSource']} claim(s) carry no source",
                }
            )
        if claim_summary["simulated"]:
            needs_revision = True
            reasons.append(
                {
                    "code": "simulated_claim",
                    "detail": f"{claim_summary['simulated']} claim(s) use simulated data",
                }
            )
        if claim_summary["locatorGaps"]:
            needs_revision = True
            reasons.append(
                {
                    "code": "locator_gap",
                    "detail": f"{claim_summary['locatorGaps']} source(s) lack a locator",
                }
            )
        if claim_summary["total"] == 0:
            needs_revision = True
            reasons.append(
                {"code": "no_claims", "detail": "the thesis records no claims to verify"}
            )
        if chapter_summary["empty"]:
            needs_revision = True
            reasons.append(
                {
                    "code": "empty_chapters",
                    "detail": f"{chapter_summary['empty']} chapter(s) have an empty body",
                }
            )
        if quality is not None:
            threshold = DEFAULT_MIN_QUALITY if min_quality_score is None else float(min_quality_score)
            score = quality.get("computableScore")
            if score is None:
                needs_revision = True
                reasons.append(
                    {"code": "quality_unassessed", "detail": "no dimension was computable"}
                )
            elif float(score) < threshold:
                needs_revision = True
                reasons.append(
                    {
                        "code": "quality_below_threshold",
                        "detail": f"computable score {float(score):.2f} < {threshold:.2f}",
                    }
                )

        verdict = BLOCKED if blocking else (NEEDS_REVISION if needs_revision else PASS)
        rework = citation_rework + claim_rework + chapter_rework
        digest = hashlib.sha256(
            f"{project_id}|{paper_ref}|{verdict}|{json.dumps(reasons, sort_keys=True)}"
            f"|{len(rework)}".encode("utf-8")
        ).hexdigest()[:12]
        # Every invocation is a distinct, append-only historical record, so the
        # content digest is only a readable prefix and never the whole identity.
        run_id = f"qg_{digest}_{uuid.uuid4().hex[:8]}"
        record = self.store.add_quality_gate_run(
            project_id,
            run_id,
            paper_ref=paper_ref,
            verdict=verdict,
            reasons=reasons,
            citation_summary=citation_summary,
            claim_summary=claim_summary,
            quality_run_id=quality_run_id,
            created_by=created_by,
        )
        payload = self._camel(record)
        payload["chapterSummary"] = chapter_summary
        payload["quality"] = quality
        payload["rework"] = rework
        return payload

    def get_run(self, project_id: str, run_id: str) -> dict[str, Any]:
        row = self.store.get_quality_gate_run(project_id, run_id)
        return self._camel(row)

    def list_runs(self, project_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        return [self._camel(row) for row in self.store.list_quality_gate_runs(project_id, limit=limit)]

    @staticmethod
    def _camel(row: dict[str, Any]) -> dict[str, Any]:
        payload = {
            "runId": row.get("run_id", ""),
            "projectId": row.get("project_id", ""),
            "paperRef": row.get("paper_ref", ""),
            "verdict": row.get("verdict", ""),
            "reasons": row.get("reasons", []),
            "citationSummary": row.get("citationSummary", {}),
            "claimSummary": row.get("claimSummary", {}),
            "qualityRunId": row.get("quality_run_id", ""),
            "createdAt": row.get("created_at", ""),
            "createdBy": row.get("created_by", ""),
        }
        return payload


__all__ = [
    "BLOCKED",
    "NEEDS_REVISION",
    "PASS",
    "VERDICTS",
    "QualityGateError",
    "QualityGateService",
]
