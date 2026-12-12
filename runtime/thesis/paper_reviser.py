"""RC8: intelligent paper revision driven by review findings.

Turns review findings into deterministic, evidence-anchored revisions of a draft paper. Each
finding is mapped to the claim/section it concerns and produces a bounded revision action --
``annotate``, ``clarify`` or ``flag`` -- applied to the real draft text. There is deliberately
no action that rewrites data, numbers or evidence: a numeric inconsistency, a missing
locator or an unverified source is only *flagged* for a human, never auto-corrected and never
fabricated.

Every revision pass:

* keeps the original draft as an immutable version and stores the revised text as a new version
  in an append-only chain (the original is never overwritten);
* records each action with its anchored before/after text and the review finding it addresses;
* computes a real before/after diff;
* re-runs Claim Verification (RC6.4) and Quality Evaluation (RC6.6) so the effect of the
  revision on the evidence chain is measured, not asserted.

The revision itself is deterministic and offline-testable; no model call is involved.
"""

from __future__ import annotations
import logging
import sys

import difflib
import hashlib
import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from runtime.thesis.evidence_graph import EvidenceGraphService, _now

# ---- action types ---------------------------------------------------------
ANNOTATE = "annotate"
CLARIFY = "clarify"
FLAG = "flag"

# ---- run states -----------------------------------------------------------
RUN_RUNNING = "running"
RUN_COMPLETED = "completed"
RUN_NO_CHANGES = "no_changes"

# Map each review finding category to a revision action. Data/evidence problems are flagged
# (never silently corrected); over-strong assertions are clarified with a bounded qualifier.
_ACTION_BY_CATEGORY = {
    "assertion_not_established": CLARIFY,
    "evidence_missing": FLAG,
    "numeric_inconsistency": FLAG,
    "source_unverified": FLAG,
    "locator_missing": FLAG,
}



_log = logging.getLogger(__name__)
class RevisionError(ValueError):
    """A revision request the engine refuses."""


@dataclass
class RevisionAction:
    """One deterministic edit, anchored to real draft text."""

    finding_id: str
    claim_id: str
    category: str
    action_type: str
    target_section: str
    before_text: str
    after_text: str
    note: str = ""


@dataclass
class RevisionReport:
    run_id: str
    project_id: str
    review_run_id: str
    state: str
    actions: list[dict[str, Any]] = field(default_factory=list)
    version_id: str = ""
    parent_version_id: str = ""
    diff: str = ""
    re_verified: int = 0
    re_evaluated: bool = False
    created_at: str = ""


def _content_sha256(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


class PaperReviser:
    """Evidence-driven, deterministic paper revision over review findings."""

    def __init__(self, graph: EvidenceGraphService, store: Any = None, project_id: str = "") -> None:
        self.graph = graph
        self.store = store
        self.project_id = project_id

    # ------------------------------------------------------------------ public
    def revise(
        self,
        draft_text: str,
        *,
        project_id: str = "",
        review_run_id: str = "",
        re_verify: bool = True,
    ) -> dict[str, Any]:
        """Revise ``draft_text`` against the project's review findings and persist the result."""

        project_id = project_id or self.project_id
        if not project_id:
            raise RevisionError("a project id is required to revise a paper")
        if not (draft_text or "").strip():
            raise RevisionError("a revision needs draft text to revise")

        findings = self._load_findings(project_id)
        if not findings:
            # Nothing to revise: do not touch the draft, but report honestly.
            return {
                "runId": "",
                "projectId": project_id,
                "reviewRunId": review_run_id,
                "state": RUN_NO_CHANGES,
                "actions": [],
                "reason": "no review findings to revise",
            }

        actions, revised_text = self._apply_revisions(project_id, draft_text, findings)

        run_id = self._persist_run(project_id, review_run_id)
        # Preserve the original as version 0, the revision as version 1.
        original_version_id = self._persist_version(
            project_id, run_id, draft_text, parent_version_id="", version_index=0
        )
        revised_version_id = self._persist_version(
            project_id, run_id, revised_text,
            parent_version_id=original_version_id, version_index=1,
        )
        self._persist_actions(project_id, run_id, actions)
        self._finalize_run(project_id, run_id, len(actions))

        re_verified = 0
        re_evaluated = False
        if re_verify:
            re_verified = self._re_verify(project_id, actions)
            re_evaluated = self._re_evaluate(project_id)

        diff = self._compute_diff(draft_text, revised_text)
        return self._report(
            project_id, run_id, review_run_id, RUN_COMPLETED, actions,
            revised_version_id, original_version_id, diff, re_verified, re_evaluated,
        )

    def get_revision(self, project_id: str, run_id: str) -> dict[str, Any]:
        run = self.graph._conn().execute(
            "SELECT * FROM revision_runs WHERE project_id=? AND run_id=?",
            (project_id, run_id),
        ).fetchone()
        if run is None:
            raise RevisionError(f"unknown revision run: {run_id}")
        run_row = dict(run)
        actions = [
            dict(row)
            for row in self.graph._conn().execute(
                "SELECT * FROM revision_actions WHERE project_id=? AND run_id=?"
                " ORDER BY created_at, action_id",
                (project_id, run_id),
            )
        ]
        versions = [
            dict(row)
            for row in self.graph._conn().execute(
                "SELECT * FROM revision_versions WHERE project_id=? AND run_id=?"
                " ORDER BY version_index, version_id",
                (project_id, run_id),
            )
        ]
        return {
            "runId": run_row["run_id"],
            "projectId": run_row["project_id"],
            "reviewRunId": run_row["review_run_id"],
            "state": run_row["state"],
            "versionCount": run_row["version_count"],
            "createdAt": run_row["created_at"],
            "finishedAt": run_row["finished_at"],
            "actions": actions,
            "versions": versions,
        }

    def list_revisions(self, project_id: str) -> list[dict[str, Any]]:
        rows = self.graph._conn().execute(
            "SELECT * FROM revision_runs WHERE project_id=? ORDER BY created_at, run_id",
            (project_id,),
        ).fetchall()
        return [
            {
                "runId": r["run_id"],
                "reviewRunId": r["review_run_id"],
                "state": r["state"],
                "versionCount": r["version_count"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]

    def list_versions(self, project_id: str) -> list[dict[str, Any]]:
        rows = self.graph._conn().execute(
            "SELECT * FROM revision_versions WHERE project_id=? ORDER BY run_id, version_index, version_id",
            (project_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_version_text(self, project_id: str, version_id: str) -> str:
        row = self.graph._conn().execute(
            "SELECT content FROM revision_versions WHERE project_id=? AND version_id=?",
            (project_id, version_id),
        ).fetchone()
        if row is None:
            raise RevisionError(f"unknown revision version: {version_id}")
        return row["content"]

    # ------------------------------------------------------------------ planning
    def _load_findings(self, project_id: str) -> list[dict[str, Any]]:
        rows = self.graph._conn().execute(
            "SELECT * FROM review_findings WHERE project_id=?"
            " ORDER BY created_at, finding_id",
            (project_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def _claim_text(self, project_id: str, claim_id: str) -> str:
        if not claim_id:
            return ""
        try:
            return self.graph.get_claim(project_id, claim_id).get("text", "")
        except Exception:  # noqa: BLE001 - a dangling claim id is just unmapped
            _log.debug("suppressed exception at %s:%d: %s", __name__, 237, sys.exc_info()[1])
            return ""

    def _plan_action(self, project_id: str, finding: dict[str, Any], draft_text: str):
        """Map one finding to a revision action anchored to real draft text."""

        category = finding.get("category", "")
        claim_id = finding.get("claim_id", "")
        action_type = _ACTION_BY_CATEGORY.get(category, FLAG)
        claim_text = self._claim_text(project_id, claim_id)
        note = finding.get("message", "")
        if action_type == CLARIFY:
            note = f"Clarified assertion: {note}" if note else "Clarified assertion scope"
        else:
            note = f"Flagged for review: {note}" if note else "Flagged for review"

        anchor = claim_text if claim_text and claim_text in draft_text else ""
        before = anchor
        if anchor:
            after = anchor + " " + note.rstrip() + "."
            target_section = claim_text[:40]
        else:
            after = ""
            target_section = ""
        return RevisionAction(
            finding_id=finding.get("finding_id", ""),
            claim_id=claim_id,
            category=category,
            action_type=action_type,
            target_section=target_section,
            before_text=before,
            after_text=after,
            note=note,
        )

    def _apply_revisions(
        self, project_id: str, draft_text: str, findings: list[dict[str, Any]]
    ) -> tuple[list[RevisionAction], str]:
        """Build the revised text by inserting one annotation per distinct anchored claim."""

        planned: list[RevisionAction] = []
        notes_by_anchor: dict[str, list[RevisionAction]] = {}
        unmapped: list[RevisionAction] = []
        for finding in findings:
            action = self._plan_action(project_id, finding, draft_text)
            planned.append(action)
            if action.before_text:
                notes_by_anchor.setdefault(action.before_text, []).append(action)
            else:
                unmapped.append(action)

        # Apply the anchored annotations to the draft, longest anchor first so shorter
        # substrings do not collide with a longer claim's note.
        revised = draft_text
        for anchor in sorted(notes_by_anchor, key=len, reverse=True):
            actions = notes_by_anchor[anchor]
            combined = " ".join(a.after_text for a in actions)
            revised = revised.replace(anchor, combined, 1)
        return planned, revised

    # ------------------------------------------------------------------ re-verification
    def _re_verify(self, project_id: str, actions: list[RevisionAction]) -> int:
        from runtime.thesis.claim_verifier import ClaimVerificationService

        service = ClaimVerificationService(self.graph)
        verified = 0
        seen_claims: set[str] = set()
        for action in actions:
            claim_id = action.claim_id
            if not claim_id or claim_id in seen_claims:
                continue
            if not self._claim_exists(project_id, claim_id):
                # A dangling claim id (e.g. a finding whose claim was never persisted) cannot be
                # re-verified; skip it rather than aborting the whole revision pass.
                continue
            seen_claims.add(claim_id)
            evidence_ids = [
                e["evidence_id"]
                for e in self.graph.get_claim_graph(project_id, claim_id).get("evidence", [])
            ]
            for evidence_id in evidence_ids:
                service.verify(project_id, claim_id, evidence_id, record=True)
                verified += 1
        return verified

    def _claim_exists(self, project_id: str, claim_id: str) -> bool:
        row = self.graph._conn().execute(
            "SELECT 1 FROM evidence_claims WHERE project_id=? AND claim_id=?",
            (project_id, claim_id),
        ).fetchone()
        return row is not None

    def _re_evaluate(self, project_id: str) -> bool:
        from runtime.thesis.quality_evaluator import QualityEvaluator

        QualityEvaluator(self.graph).evaluate(project_id, "revised")
        return True

    # ------------------------------------------------------------------ helpers
    def _compute_diff(self, original: str, revised: str) -> str:
        diff = difflib.unified_diff(
            original.splitlines(), revised.splitlines(),
            fromfile="original", tofile="revised", lineterm="",
        )
        return "\n".join(diff)

    def _report(
        self, project_id, run_id, review_run_id, state, actions, version_id,
        parent_version_id, diff, re_verified, re_evaluated,
    ) -> dict[str, Any]:
        return {
            "runId": run_id,
            "projectId": project_id,
            "reviewRunId": review_run_id,
            "state": state,
            "actions": [
                {
                    "findingId": a.finding_id,
                    "claimId": a.claim_id,
                    "category": a.category,
                    "actionType": a.action_type,
                    "targetSection": a.target_section,
                    "before": a.before_text,
                    "after": a.after_text,
                    "note": a.note,
                }
                for a in actions
            ],
            "versionId": version_id,
            "parentVersionId": parent_version_id,
            "diff": diff,
            "reVerified": re_verified,
            "reEvaluated": re_evaluated,
            "createdAt": _now(),
        }

    # ------------------------------------------------------------------ persistence
    def _persist_run(self, project_id: str, review_run_id: str) -> str:
        run_id = f"rev_{uuid.uuid4().hex[:12]}"
        with self.graph.transaction():
            self.graph._conn().execute(
                "INSERT INTO revision_runs"
                " (run_id, project_id, review_run_id, state, created_at) VALUES (?,?,?,?,?)",
                (run_id, project_id, review_run_id, RUN_RUNNING, _now()),
            )
        return run_id

    def _persist_version(
        self, project_id: str, run_id: str, content: str,
        parent_version_id: str, version_index: int,
    ) -> str:
        version_id = f"rvv_{uuid.uuid4().hex[:12]}"
        with self.graph.transaction():
            self.graph._conn().execute(
                "INSERT INTO revision_versions"
                " (version_id, run_id, project_id, content_sha256, content,"
                "  version_index, parent_version_id, created_at) VALUES (?,?,?,?,?,?,?,?)",
                (
                    version_id, run_id, project_id, _content_sha256(content), content,
                    version_index, parent_version_id, _now(),
                ),
            )
        return version_id

    def _persist_actions(self, project_id: str, run_id: str, actions: list[RevisionAction]) -> None:
        with self.graph.transaction():
            conn = self.graph._conn()
            for action in actions:
                conn.execute(
                    "INSERT INTO revision_actions"
                    " (action_id, run_id, project_id, finding_id, claim_id, category,"
                    "  action_type, target_section, before_text, after_text, created_at)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        f"rac_{uuid.uuid4().hex[:12]}", run_id, project_id,
                        action.finding_id, action.claim_id, action.category,
                        action.action_type, action.target_section, action.before_text,
                        action.after_text, _now(),
                    ),
                )

    def _finalize_run(self, project_id: str, run_id: str, action_count: int) -> None:
        with self.graph.transaction():
            self.graph._conn().execute(
                "UPDATE revision_runs SET state=?, version_count=?, finished_at=?"
                " WHERE project_id=? AND run_id=?",
                (RUN_COMPLETED, 2, _now(), project_id, run_id),
            )


__all__ = [
    "ANNOTATE", "CLARIFY", "FLAG",
    "RUN_RUNNING", "RUN_COMPLETED", "RUN_NO_CHANGES",
    "RevisionError", "RevisionAction", "RevisionReport", "PaperReviser",
]
