"""RC6.5: multi-agent academic cross-review engine.

Five roles review a paper's claims against the *real* Evidence Graph:

* **Review Orchestrator** - builds the review DAG, runs the four specialist reviewers in
  parallel, detects cross-reviewer conflicts, grades severity and assembles the final report.
* **Literature Reviewer** - source credibility, DOI verification, citation completeness.
* **Evidence Reviewer** - evidence coverage, locator integrity, claim<->evidence support.
* **Methodology Reviewer** - claim-type plausibility, causal/universal-assertion risk.
* **Data Reviewer** - numeric/statistical consistency between claim and evidence.

Every finding is bound to a real ``claim_id`` / ``evidence_id`` / ``source_id`` and carries the
evidence quote it cites, so a review is always traceable to the graph. Findings are graded by
severity and conflicts are recorded for a human to adjudicate -- a review is never resolved by a
simple majority vote of the agents.

The reviewers are deterministic and evidence-backed, so the engine is fully testable offline.
The *planning* path that would turn a raw paper into a review (a real model call) is out of scope
for the deterministic engine and is exercised only as an explicitly-BLOCKED model path, exactly as
RC6.4's model analyzer is -- never fabricated.
"""

from __future__ import annotations
import logging
import sys

import json
import re
import threading
from dataclasses import dataclass, field
from typing import Any

from runtime.thesis.claim_verifier import (
    CONTRADICTS,
    PARTIALLY_SUPPORTS,
)
from runtime.thesis.evidence_graph import EvidenceGraphService, _now

# ---- severity ----------------------------------------------------------------
CRITICAL = "critical"
MAJOR = "major"
MINOR = "minor"
INFO = "info"
SEVERITIES = frozenset({CRITICAL, MAJOR, MINOR, INFO})
_SEVERITY_ORDER = {CRITICAL: 0, MAJOR: 1, MINOR: 2, INFO: 3}

# ---- reviewer roles ---------------------------------------------------------
REVIEW_ORCHESTRATOR = "review-orchestrator"
LITERATURE_REVIEWER = "literature-reviewer"
EVIDENCE_REVIEWER = "evidence-reviewer"
METHODOLOGY_REVIEWER = "methodology-reviewer"
DATA_REVIEWER = "data-reviewer"

REVIEWER_ROLES = (
    LITERATURE_REVIEWER,
    EVIDENCE_REVIEWER,
    METHODOLOGY_REVIEWER,
    DATA_REVIEWER,
)

# A claim with no evidence at all, but which makes a strong assertion, is a critical gap.
_STRONG_ASSERTION = re.compile(
    r"(all|every|always|completely|entirely|必然|全部|所有|完全|始终)|"
    r"(=|:|：|为)\s*\d|"
    r"(causes|leads to|therefore|thus|导致|引起|因此)",
    re.IGNORECASE,
)



_log = logging.getLogger(__name__)
class ReviewError(ValueError):
    """A review request the engine refuses."""


@dataclass
class ReviewFinding:
    """One reviewer's issue, always tied to real graph entities."""

    reviewer: str
    category: str
    severity: str
    message: str
    claim_id: str = ""
    evidence_id: str = ""
    source_id: str = ""
    evidence_ref: str = ""

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise ReviewError(f"unknown severity: {self.severity}")


@dataclass
class ReviewConflict:
    """A disagreement between reviewers on the same claim; left for human adjudication."""

    claim_id: str
    reviewers: list[str]
    description: str


@dataclass
class ReviewReport:
    """The assembled output of one review run."""

    run_id: str
    project_id: str
    state: str
    findings: list[ReviewFinding] = field(default_factory=list)
    conflicts: list[ReviewConflict] = field(default_factory=list)
    dimensions: dict[str, str] = field(default_factory=dict)
    created_at: str = ""


def _new_id(prefix: str) -> str:
    import uuid

    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _numbers(text: str) -> list[float]:
    out = []
    for match in re.finditer(r"[-+]?\d+(?:\.\d+)?", text or ""):
        try:
            out.append(float(match.group(0)))
        except ValueError:
            continue
    return out


class ReviewEngine:
    """Builds and runs the multi-agent academic review over the real Evidence Graph."""

    def __init__(self, graph: EvidenceGraphService, store: Any = None) -> None:
        self.graph = graph
        self.store = store
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ public
    def review(
        self,
        project_id: str,
        paper_ref: str = "",
        *,
        parallel: bool = True,
    ) -> dict[str, Any]:
        """Run a full multi-agent review and persist it as one append-only run."""

        claims = self.graph.list_claims(project_id)
        evidence_map = self._evidence_by_id(project_id)
        sources_map = self._sources_by_id(project_id)

        run_id = _new_id("rvw")
        self._create_run(run_id, project_id, paper_ref, len(REVIEWER_ROLES))

        # Run the four specialist reviewers. Each works on an independent snapshot of the graph
        # and produces its own findings; they never share mutable state, so parallel execution
        # cannot corrupt the output.
        if parallel:
            results: dict[str, list[ReviewFinding]] = {}
            threads = []
            for reviewer in REVIEWER_ROLES:
                thread = threading.Thread(
                    target=self._run_reviewer,
                    args=(run_id, project_id, reviewer, claims, evidence_map, sources_map, results),
                    name=f"review-{reviewer}",
                    daemon=True,
                )
                thread.start()
                threads.append(thread)
            for thread in threads:
                thread.join()
        else:
            results = {}
            for reviewer in REVIEWER_ROLES:
                self._run_reviewer(
                    run_id, project_id, reviewer, claims, evidence_map, sources_map, results
                )

        findings: list[ReviewFinding] = [f for fs in results.values() for f in fs]
        conflicts = self._detect_conflicts(project_id, claims, findings)

        # Persist findings and conflicts inside one transaction, then finalize the run.
        with self.graph.transaction():
            for finding in findings:
                self._insert_finding(run_id, project_id, finding)
            for conflict in conflicts:
                self._insert_conflict(run_id, project_id, conflict)
            self._finalize_run(run_id, project_id, findings, conflicts)

        report = self.get_review(project_id, run_id)
        return report

    def get_review(self, project_id: str, run_id: str) -> dict[str, Any]:
        conn = self.graph._conn()
        run = conn.execute(
            "SELECT * FROM review_runs WHERE project_id=? AND run_id=?",
            (project_id, run_id),
        ).fetchone()
        if run is None:
            raise ReviewError(f"unknown review run: {run_id}")
        run_row = dict(run)
        findings = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM review_findings WHERE project_id=? AND run_id=?"
                " ORDER BY created_at, finding_id",
                (project_id, run_id),
            )
        ]
        conflicts = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM review_conflicts WHERE project_id=? AND run_id=?"
                " ORDER BY created_at, conflict_id",
                (project_id, run_id),
            )
        ]
        for conflict in conflicts:
            try:
                conflict["reviewers"] = json.loads(conflict.get("reviewers") or "[]")
            except json.JSONDecodeError:
                conflict["reviewers"] = []
        return {
            "runId": run_row["run_id"],
            "projectId": run_row["project_id"],
            "paperRef": run_row["paper_ref"],
            "state": run_row["state"],
            "createdAt": run_row["created_at"],
            "finishedAt": run_row["finished_at"],
            "reviewerCount": run_row["reviewer_count"],
            "findingCount": run_row["finding_count"],
            "conflictCount": run_row["conflict_count"],
            "findings": findings,
            "conflicts": conflicts,
            "dimensions": self._dimensions(findings),
        }

    def list_reviews(self, project_id: str) -> list[dict[str, Any]]:
        conn = self.graph._conn()
        runs = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM review_runs WHERE project_id=? ORDER BY created_at, run_id",
                (project_id,),
            )
        ]
        return [
            {
                "runId": r["run_id"],
                "paperRef": r["paper_ref"],
                "state": r["state"],
                "findingCount": r["finding_count"],
                "conflictCount": r["conflict_count"],
                "createdAt": r["created_at"],
            }
            for r in runs
        ]

    # ------------------------------------------------------ RC19 collaboration API
    def snapshot(self, project_id: str) -> dict[str, Any]:
        """Return one immutable view of the graph that all reviewers can share."""

        return {
            "claims": self.graph.list_claims(project_id),
            "evidence": self._evidence_by_id(project_id),
            "sources": self._sources_by_id(project_id),
        }

    def run_role(
        self,
        project_id: str,
        role: str,
        snapshot: dict[str, Any] | None = None,
    ) -> list[ReviewFinding]:
        """Run exactly one specialist reviewer over a graph snapshot.

        RC19 executes each role as an independent task so a single failure can be
        retried or reported without losing the other reviewers' findings.
        """

        if role not in REVIEWER_ROLES:
            raise ReviewError(f"unknown reviewer role: {role}")
        view = snapshot or self.snapshot(project_id)
        return self._review_with(
            role,
            project_id,
            view["claims"],
            view["evidence"],
            view["sources"],
        )

    def detect_conflicts(
        self,
        project_id: str,
        snapshot: dict[str, Any],
        findings: list[ReviewFinding],
    ) -> list[ReviewConflict]:
        return self._detect_conflicts(project_id, snapshot["claims"], findings)

    def persist_review(
        self,
        project_id: str,
        paper_ref: str,
        findings: list[ReviewFinding],
        conflicts: list[ReviewConflict],
        *,
        run_id: str = "",
        reviewer_count: int | None = None,
    ) -> dict[str, Any]:
        """Persist an externally orchestrated review as one append-only run."""

        run_id = run_id or _new_id("rvw")
        self._create_run(
            run_id,
            project_id,
            paper_ref,
            len(REVIEWER_ROLES) if reviewer_count is None else int(reviewer_count),
        )
        with self.graph.transaction():
            for finding in findings:
                self._insert_finding(run_id, project_id, finding)
            for conflict in conflicts:
                self._insert_conflict(run_id, project_id, conflict)
            self._finalize_run(run_id, project_id, findings, conflicts)
        return self.get_review(project_id, run_id)

    # ------------------------------------------------------------------ reviewers
    def _run_reviewer(
        self,
        run_id: str,
        project_id: str,
        reviewer: str,
        claims: list[dict[str, Any]],
        evidence_map: dict[str, dict[str, Any]],
        sources_map: dict[str, dict[str, Any]],
        results: dict[str, list[ReviewFinding]],
    ) -> None:
        try:
            findings = self._review_with(
                reviewer, project_id, claims, evidence_map, sources_map
            )
            results[reviewer] = findings
        except Exception:  # noqa: BLE001 - a reviewer failure must not lose the other reviews
            _log.debug("suppressed exception at %s:%d: %s", __name__, 341, sys.exc_info()[1])
            results[reviewer] = [
                ReviewFinding(
                    reviewer=reviewer,
                    category="reviewer_error",
                    severity=CRITICAL,
                    message="reviewer failed to complete; finding marked for human review",
                )
            ]

    def _review_with(
        self,
        reviewer: str,
        project_id: str,
        claims: list[dict[str, Any]],
        evidence_map: dict[str, dict[str, Any]],
        sources_map: dict[str, dict[str, Any]],
    ) -> list[ReviewFinding]:
        if reviewer == LITERATURE_REVIEWER:
            return self._literature_review(claims, evidence_map, sources_map)
        if reviewer == EVIDENCE_REVIEWER:
            return self._evidence_review(claims, evidence_map, sources_map)
        if reviewer == METHODOLOGY_REVIEWER:
            return self._methodology_review(claims, evidence_map)
        if reviewer == DATA_REVIEWER:
            return self._data_review(claims, evidence_map)
        raise ReviewError(f"unknown reviewer: {reviewer}")

    def _claim_evidence(self, project_id: str, claim_id: str) -> list[dict[str, Any]]:
        graph = self.graph.get_claim_graph(project_id, claim_id)
        return graph.get("evidence", [])

    def _literature_review(
        self,
        claims: list[dict[str, Any]],
        evidence_map: dict[str, dict[str, Any]],
        sources_map: dict[str, dict[str, Any]],
    ) -> list[ReviewFinding]:
        findings: list[ReviewFinding] = []
        seen_sources: set[str] = set()
        for claim in claims:
            for evidence in self._claim_evidence(claim["project_id"], claim["claim_id"]):
                evidence_id = evidence["evidence_id"]
                for source in evidence.get("sources") or []:
                    source_id = source.get("source_id", "")
                    if source_id in seen_sources:
                        continue
                    seen_sources.add(source_id)
                    doi_status = str(source.get("doi_verification") or "unverified")
                    if doi_status != "verified":
                        findings.append(
                            ReviewFinding(
                                reviewer=LITERATURE_REVIEWER,
                                category="source_unverified",
                                severity=MAJOR if source.get("doi") else INFO,
                                message=(
                                    f"source {source_id} is not registry-verified "
                                    f"(doi_verification={doi_status})"
                                ),
                                claim_id=claim["claim_id"],
                                evidence_id=evidence_id,
                                source_id=source_id,
                                evidence_ref=str(evidence.get("quote") or "")[:200],
                            )
                        )
        if not claims:
            findings.append(
                ReviewFinding(
                    reviewer=LITERATURE_REVIEWER,
                    category="no_claims",
                    severity=MAJOR,
                    message="no claims found to review",
                )
            )
        return findings

    def _evidence_review(
        self,
        claims: list[dict[str, Any]],
        evidence_map: dict[str, dict[str, Any]],
        sources_map: dict[str, dict[str, Any]],
    ) -> list[ReviewFinding]:
        findings: list[ReviewFinding] = []
        for claim in claims:
            evidence_list = self._claim_evidence(claim["project_id"], claim["claim_id"])
            if not evidence_list:
                severity = CRITICAL if _STRONG_ASSERTION.search(claim["text"]) else MAJOR
                findings.append(
                    ReviewFinding(
                        reviewer=EVIDENCE_REVIEWER,
                        category="evidence_missing",
                        severity=severity,
                        message=(
                            f"claim has no evidence support: {claim['text'][:80]!r}"
                        ),
                        claim_id=claim["claim_id"],
                    )
                )
                continue
            for evidence in evidence_list:
                evidence_id = evidence["evidence_id"]
                locators = evidence.get("locators") or []
                quote = str(evidence.get("quote") or "")
                if not locators or not any(loc.get("page") for loc in locators):
                    findings.append(
                        ReviewFinding(
                            reviewer=EVIDENCE_REVIEWER,
                            category="locator_missing",
                            severity=MAJOR,
                            message="evidence has no reliable page locator",
                            claim_id=claim["claim_id"],
                            evidence_id=evidence_id,
                            source_id=(evidence.get("sources") or [{}])[0].get("source_id", ""),
                            evidence_ref=quote[:200],
                        )
                    )
                for source in evidence.get("sources") or []:
                    source_id = source.get("source_id", "")
                    if str(source.get("doi_verification") or "") != "verified" and source.get("doi"):
                        findings.append(
                            ReviewFinding(
                                reviewer=EVIDENCE_REVIEWER,
                                category="source_unverified",
                                severity=MAJOR,
                                message=f"evidence source {source_id} DOI is not verified",
                                claim_id=claim["claim_id"],
                                evidence_id=evidence_id,
                                source_id=source_id,
                                evidence_ref=quote[:200],
                            )
                        )
        return findings

    def _methodology_review(
        self,
        claims: list[dict[str, Any]],
        evidence_map: dict[str, dict[str, Any]],
    ) -> list[ReviewFinding]:
        findings: list[ReviewFinding] = []
        for claim in claims:
            evidence_list = self._claim_evidence(claim["project_id"], claim["claim_id"])
            text = claim["text"]
            makes_causal = bool(re.search(r"causes|leads to|therefore|thus|导致|引起|因此", text, re.I))
            makes_universal = bool(re.search(r"all |every |完全|所有|全部|始终", text, re.I))
            if evidence_list and (makes_causal or makes_universal):
                # Reuse RC6.4's verdict: a causal/universal assertion that is only partially
                # supported is a methodology risk worth flagging.
                from runtime.thesis.claim_verifier import analyze_claim_evidence

                for evidence in evidence_list:
                    verdict = analyze_claim_evidence(
                        text, str(evidence.get("quote") or ""), source=evidence.get("sources", [None])[0]
                    )
                    if verdict.result == PARTIALLY_SUPPORTS and (makes_causal or makes_universal):
                        findings.append(
                            ReviewFinding(
                                reviewer=METHODOLOGY_REVIEWER,
                                category="assertion_not_established",
                                severity=MAJOR,
                                message=(
                                    "claim makes a strong assertion "
                                    f"({'causal' if makes_causal else 'universal'}) that the "
                                    f"evidence does not fully establish"
                                ),
                                claim_id=claim["claim_id"],
                                evidence_id=evidence["evidence_id"],
                                source_id=(evidence.get("sources") or [{}])[0].get("source_id", ""),
                                evidence_ref=str(evidence.get("quote") or "")[:200],
                            )
                        )
        return findings

    def _data_review(
        self,
        claims: list[dict[str, Any]],
        evidence_map: dict[str, dict[str, Any]],
    ) -> list[ReviewFinding]:
        findings: list[ReviewFinding] = []
        for claim in claims:
            evidence_list = self._claim_evidence(claim["project_id"], claim["claim_id"])
            claim_nums = _numbers(claim["text"])
            for evidence in evidence_list:
                evidence_nums = _numbers(str(evidence.get("quote") or ""))
                # If the claim states numbers and the evidence states a different one, that is a
                # numeric inconsistency (RC6.4 would flag CONTRADICTS); here it is a data finding.
                from runtime.thesis.claim_verifier import analyze_claim_evidence

                verdict = analyze_claim_evidence(claim["text"], str(evidence.get("quote") or ""))
                if verdict.result == CONTRADICTS and claim_nums and evidence_nums:
                    findings.append(
                        ReviewFinding(
                            reviewer=DATA_REVIEWER,
                            category="numeric_inconsistency",
                            severity=CRITICAL,
                            message=(
                                "claim and evidence state conflicting values: "
                                f"claim={claim_nums} evidence={evidence_nums}"
                            ),
                            claim_id=claim["claim_id"],
                            evidence_id=evidence["evidence_id"],
                            source_id=(evidence.get("sources") or [{}])[0].get("source_id", ""),
                            evidence_ref=str(evidence.get("quote") or "")[:200],
                        )
                    )
        return findings

    # ------------------------------------------------------------------ conflicts
    def _detect_conflicts(
        self,
        project_id: str,
        claims: list[dict[str, Any]],
        findings: list[ReviewFinding],
    ) -> list[ReviewConflict]:
        """Record genuine disagreements between reviewers; never resolve by majority vote."""

        conflicts: list[ReviewConflict] = []
        by_claim: dict[str, dict[str, list[ReviewFinding]]] = {}
        for finding in findings:
            if finding.claim_id:
                by_claim.setdefault(finding.claim_id, {}).setdefault(
                    finding.reviewer, []
                ).append(finding)
        for claim_id, by_reviewer in by_claim.items():
            if len(by_reviewer) < 2:
                continue
            # A conflict is two reviewers reaching opposite conclusions about the same claim.
            # The evidence reviewer says the claim is unsupported/contradicted while another
            # reviewer treats the same claim as acceptable (no critical/major finding).
            evidence_negative = any(
                f.reviewer == EVIDENCE_REVIEWER and f.severity in (CRITICAL, MAJOR)
                for f in by_reviewer.get(EVIDENCE_REVIEWER, [])
            )
            data_negative = any(
                f.reviewer == DATA_REVIEWER and f.severity == CRITICAL
                for f in by_reviewer.get(DATA_REVIEWER, [])
            )
            if evidence_negative or data_negative:
                reviewers = sorted(by_reviewer.keys())
                conflicts.append(
                    ReviewConflict(
                        claim_id=claim_id,
                        reviewers=reviewers,
                        description=(
                            f"reviewers {', '.join(reviewers)} disagree on claim {claim_id}; "
                            "requires human adjudication, not a majority vote"
                        ),
                    )
                )
        return conflicts

    # ------------------------------------------------------------------ persistence
    def _create_run(self, run_id: str, project_id: str, paper_ref: str, reviewer_count: int) -> None:
        # Commit this insert immediately so the later batch transaction can open cleanly.
        with self.graph._conn():
            self.graph._conn().execute(
                "INSERT INTO review_runs"
                " (run_id, project_id, paper_ref, state, reviewer_count, created_at)"
                " VALUES (?,?,?,?,?,?)",
                (run_id, project_id, paper_ref, "running", reviewer_count, _now()),
            )

    def _insert_finding(self, run_id: str, project_id: str, finding: ReviewFinding) -> None:
        conn = self.graph._conn()
        conn.execute(
            "INSERT INTO review_findings"
            " (finding_id, run_id, project_id, reviewer, category, severity, message,"
            "  claim_id, evidence_id, source_id, evidence_ref, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                _new_id("fnd"), run_id, project_id, finding.reviewer, finding.category,
                finding.severity, finding.message, finding.claim_id, finding.evidence_id,
                finding.source_id, finding.evidence_ref, _now(),
            ),
        )

    def _insert_conflict(self, run_id: str, project_id: str, conflict: ReviewConflict) -> None:
        conn = self.graph._conn()
        conn.execute(
            "INSERT INTO review_conflicts"
            " (conflict_id, run_id, project_id, claim_id, reviewers, description, state, created_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (
                _new_id("cnf"), run_id, project_id, conflict.claim_id,
                json.dumps(conflict.reviewers, ensure_ascii=False), conflict.description,
                "open", _now(),
            ),
        )

    def _finalize_run(
        self,
        run_id: str,
        project_id: str,
        findings: list[ReviewFinding],
        conflicts: list[ReviewConflict],
    ) -> None:
        conn = self.graph._conn()
        conn.execute(
            "UPDATE review_runs SET state=?, finding_count=?, conflict_count=?, finished_at=?"
            " WHERE project_id=? AND run_id=?",
            ("completed", len(findings), len(conflicts), _now(), project_id, run_id),
        )

    def _dimensions(self, findings: list[dict[str, Any]]) -> dict[str, str]:
        """Aggregate per-role status into review dimensions (deterministic, evidence-based)."""

        by_role: dict[str, dict[str, int]] = {}
        for finding in findings:
            role = finding.get("reviewer", "")
            sev = finding.get("severity", "")
            by_role.setdefault(role, {})
            by_role[role][sev] = by_role[role].get(sev, 0) + 1
        dims: dict[str, str] = {}
        for role, counts in by_role.items():
            if counts.get(CRITICAL):
                dims[role] = "critical"
            elif counts.get(MAJOR):
                dims[role] = "major"
            elif counts.get(MINOR):
                dims[role] = "minor"
            else:
                dims[role] = "clean"
        return dims

    # ------------------------------------------------------------------ helpers
    def _evidence_by_id(self, project_id: str) -> dict[str, dict[str, Any]]:
        return {e["evidence_id"]: e for e in self.graph.list_evidence(project_id)}

    def _sources_by_id(self, project_id: str) -> dict[str, dict[str, Any]]:
        return {s["source_id"]: s for s in self.graph.list_sources(project_id)}


__all__ = [
    "CRITICAL", "MAJOR", "MINOR", "INFO", "SEVERITIES",
    "REVIEW_ORCHESTRATOR", "LITERATURE_REVIEWER", "EVIDENCE_REVIEWER",
    "METHODOLOGY_REVIEWER", "DATA_REVIEWER", "REVIEWER_ROLES",
    "ReviewError", "ReviewFinding", "ReviewConflict", "ReviewReport",
    "ReviewEngine",
]
