"""Part of the SQLite store: methods moved out of `Store` verbatim.

The mixin carries no state of its own; it reaches the connection through the
`Store` instance it is mixed into.
"""

from __future__ import annotations

import json
import hashlib
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .store_migrations import MIGRATIONS
from .store_support import (
    PROJECT_MEMORY_KINDS,
    PROJECT_RISK_SEVERITIES,
    PROJECT_RISK_STATUSES,
    SCHEMA,
    SCHEMA_VERSION,
    TERMINAL_DAG_STATES,
    TERMINAL_TASK_STATES,
    StoreError,
    _json_dumps,
    _now,
    _parse_store_ts,
)
from .store_workbench import WorkbenchStore


class StoreResearchMixin:
    def create_contradiction(
        self,
        project_id: str,
        contradiction_id: str,
        *,
        finding_a: str,
        finding_b: str,
        detail: str = "",
        status: str = "open",
        created_by: str = "",
    ) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "INSERT INTO contradictions (contradiction_id, project_id, finding_a,"
                "  finding_b, detail, status, created_at, created_by) VALUES (?,?,?,?,?,?,?,?)",
                (
                    contradiction_id, project_id, finding_a, finding_b, detail,
                    status, _now(), created_by,
                ),
            )
        return self.get_contradiction(project_id, contradiction_id)

    def get_contradiction(self, project_id: str, contradiction_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM contradictions WHERE project_id = ? AND contradiction_id = ?",
            (project_id, contradiction_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown contradiction: {contradiction_id}")
        return dict(row)

    def list_contradictions(self, project_id: str, *, status: str | None = None) -> list[dict[str, Any]]:
        if status is None:
            rows = self.conn.execute(
                "SELECT * FROM contradictions WHERE project_id = ? ORDER BY created_at, contradiction_id",
                (project_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM contradictions WHERE project_id = ? AND status = ? ORDER BY created_at, contradiction_id",
                (project_id, status),
            ).fetchall()
        return [dict(row) for row in rows]

    def link_paper_claim(self, project_id: str, paper_id: str, claim_id: str) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO paper_claims (project_id, paper_id, claim_id, created_at)"
                " VALUES (?, ?, ?, ?)",
                (project_id, paper_id, claim_id, _now()),
            )

    def link_question_claim(self, project_id: str, question_id: str, claim_id: str) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO question_claims (project_id, question_id, claim_id, created_at)"
                " VALUES (?, ?, ?, ?)",
                (project_id, question_id, claim_id, _now()),
            )

    def papers_for_claim(self, project_id: str, claim_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT p.* FROM paper_claims pc JOIN papers p ON p.paper_id = pc.paper_id"
            " WHERE pc.project_id = ? AND pc.claim_id = ? ORDER BY p.created_at, p.paper_id",
            (project_id, claim_id),
        ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            try:
                item["authors"] = json.loads(item.get("authors") or "[]")
            except json.JSONDecodeError:
                item["authors"] = []
            out.append(item)
        return out

    def questions_for_claim(self, project_id: str, claim_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT q.* FROM question_claims qc JOIN research_questions q ON q.question_id = qc.question_id"
            " WHERE qc.project_id = ? AND qc.claim_id = ? ORDER BY q.created_at, q.question_id",
            (project_id, claim_id),
        ).fetchall()
        return [dict(row) for row in rows]

    def claims_for_question(self, project_id: str, question_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT c.* FROM question_claims qc JOIN evidence_claims c ON c.claim_id = qc.claim_id"
            " WHERE qc.project_id = ? AND qc.question_id = ? ORDER BY c.created_at, c.claim_id",
            (project_id, question_id),
        ).fetchall()
        return [dict(row) for row in rows]

    def add_aggregate_verdict(
        self,
        project_id: str,
        verdict_id: str,
        *,
        claim_id: str,
        result: str,
        reason: str = "",
        evidence_ids: Any = None,
        rule_version: str = "",
        model: str = "",
    ) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "INSERT INTO aggregate_claim_verdicts (verdict_id, project_id, claim_id,"
                "  result, reason, evidence_ids, rule_version, model, created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    verdict_id, project_id, claim_id, result, reason,
                    json.dumps(list(evidence_ids or []), ensure_ascii=False),
                    rule_version, model, _now(),
                ),
            )
        return self.get_aggregate_verdict(project_id, verdict_id)

    def get_aggregate_verdict(self, project_id: str, verdict_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM aggregate_claim_verdicts WHERE project_id = ? AND verdict_id = ?",
            (project_id, verdict_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown aggregate verdict: {verdict_id}")
        item = dict(row)
        try:
            item["evidence_ids"] = json.loads(item.get("evidence_ids") or "[]")
        except json.JSONDecodeError:
            item["evidence_ids"] = []
        return item

    def list_aggregate_verdicts(self, project_id: str, *, claim_id: str | None = None) -> list[dict[str, Any]]:
        if claim_id is None:
            rows = self.conn.execute(
                "SELECT * FROM aggregate_claim_verdicts WHERE project_id = ? ORDER BY created_at, verdict_id",
                (project_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM aggregate_claim_verdicts WHERE project_id = ? AND claim_id = ? ORDER BY created_at, verdict_id",
                (project_id, claim_id),
            ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            try:
                item["evidence_ids"] = json.loads(item.get("evidence_ids") or "[]")
            except json.JSONDecodeError:
                item["evidence_ids"] = []
            out.append(item)
        return out

    # ------------------------------------------------------------ research logs
    def add_log_entry(
        self,
        project_id: str,
        entry_id: str,
        event: str,
        *,
        message: str = "",
        detail: Any = None,
    ) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "INSERT INTO project_logs (project_id, entry_id, event, message, detail, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (
                    project_id, entry_id, event, message,
                    json.dumps(dict(detail or {}), ensure_ascii=False), _now(),
                ),
            )
        return self.get_log_entry(project_id, entry_id)

    def get_log_entry(self, project_id: str, entry_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM project_logs WHERE project_id = ? AND entry_id = ?",
            (project_id, entry_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown log entry {entry_id}")
        item = dict(row)
        try:
            item["detail"] = json.loads(item.get("detail") or "{}")
        except json.JSONDecodeError:
            item["detail"] = {}
        return item

    def list_logs(self, project_id: str, limit: int = 200) -> list[dict[str, Any]]:
        # Clamp like list_backup_runs: limit=0/-1 must not raise or unbounded-scan.
        limit = max(1, min(int(limit), 1000))
        rows = self.conn.execute(
                "SELECT * FROM project_logs WHERE project_id = ?"
            " ORDER BY created_at, rowid LIMIT ?",
                (project_id, limit),
            ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            try:
                item["detail"] = json.loads(item.get("detail") or "{}")
            except json.JSONDecodeError:
                item["detail"] = {}
            out.append(item)
        return out

    # ---------------------------------------------------------------- snapshots
    def add_snapshot(
        self,
        project_id: str,
        snapshot_id: str,
        payload: str,
        content_sha256: str,
        *,
        snapshot_for: str = "",
    ) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "INSERT INTO project_snapshots"
                " (project_id, snapshot_id, snapshot_for, payload, content_sha256, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (project_id, snapshot_id, snapshot_for, payload, content_sha256, _now()),
            )
        return self.get_snapshot(project_id, snapshot_id)

    def get_snapshot(self, project_id: str, snapshot_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM project_snapshots WHERE project_id = ? AND snapshot_id = ?",
            (project_id, snapshot_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown snapshot {snapshot_id}")
        return dict(row)

    def list_snapshots(self, project_id: str) -> list[dict[str, Any]]:
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM project_snapshots WHERE project_id = ?"
                " ORDER BY created_at, rowid",
                (project_id,),
            ).fetchall()
        ]

    # -------------------------------------------------------------- RC15 study design
    def create_study_design(
        self, project_id, design_id, *, title="", kind="observational",
        question_ids=None, variables=None, sample_size="",
        inclusion_criteria=None, exclusion_criteria=None, created_by="",
    ) -> dict:
        with self.conn:
            self.conn.execute(
                "INSERT INTO study_designs (design_id, project_id, title, kind, question_ids,"
                "  variables, sample_size, inclusion_criteria, exclusion_criteria, created_at, created_by)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (design_id, project_id, title, kind,
                 json.dumps(list(question_ids or []), ensure_ascii=False),
                 json.dumps(dict(variables or {}), ensure_ascii=False),
                 sample_size,
                 json.dumps(list(inclusion_criteria or []), ensure_ascii=False),
                 json.dumps(list(exclusion_criteria or []), ensure_ascii=False),
                 _now(), created_by),
            )
        return self.get_study_design(project_id, design_id)

    def get_study_design(self, project_id, design_id):
        row = self.conn.execute(
            "SELECT * FROM study_designs WHERE project_id=? AND design_id=?",
            (project_id, design_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown study design: {design_id}")
        item = dict(row)
        try: item["question_ids"] = json.loads(item.get("question_ids") or "[]")
        except (ValueError, TypeError): item["question_ids"] = []
        try: item["variables"] = json.loads(item.get("variables") or "{}")
        except (ValueError, TypeError): item["variables"] = {}
        try: item["inclusion_criteria"] = json.loads(item.get("inclusion_criteria") or "[]")
        except (ValueError, TypeError): item["inclusion_criteria"] = []
        try: item["exclusion_criteria"] = json.loads(item.get("exclusion_criteria") or "[]")
        except (ValueError, TypeError): item["exclusion_criteria"] = []
        return item

    def list_study_designs(self, project_id):
        rows = self.conn.execute(
            "SELECT * FROM study_designs WHERE project_id=? ORDER BY created_at, design_id",
            (project_id,),
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            try: item["question_ids"] = json.loads(item.get("question_ids") or "[]")
            except (ValueError, TypeError): item["question_ids"] = []
            try: item["variables"] = json.loads(item.get("variables") or "{}")
            except (ValueError, TypeError): item["variables"] = {}
            try: item["inclusion_criteria"] = json.loads(item.get("inclusion_criteria") or "[]")
            except (ValueError, TypeError): item["inclusion_criteria"] = []
            try: item["exclusion_criteria"] = json.loads(item.get("exclusion_criteria") or "[]")
            except (ValueError, TypeError): item["exclusion_criteria"] = []
            out.append(item)
        return out

    def create_hypothesis(
        self, project_id, hypothesis_id, *, statement="", direction="positive", type="research_hypothesis",
        status="proposed", confidence=0.0, supporting_evidence=None, design_id="", created_by="",
    ) -> dict:
        with self.conn:
            self.conn.execute(
                "INSERT INTO hypotheses (hypothesis_id, project_id, design_id, statement,"
                "  direction, type, status, confidence, supporting_evidence, created_at, created_by)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (hypothesis_id, project_id, design_id, statement, direction, type,
                 status, confidence,
                 json.dumps(list(supporting_evidence or []), ensure_ascii=False),
                 _now(), created_by),
            )
        return self.get_hypothesis(project_id, hypothesis_id)

    def get_hypothesis(self, project_id, hypothesis_id):
        row = self.conn.execute(
            "SELECT * FROM hypotheses WHERE project_id=? AND hypothesis_id=?",
            (project_id, hypothesis_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown hypothesis: {hypothesis_id}")
        item = dict(row)
        try: item["supporting_evidence"] = json.loads(item.get("supporting_evidence") or "[]")
        except (ValueError, TypeError): item["supporting_evidence"] = []
        return item

    def list_hypotheses(self, project_id, *, design_id=None):
        if design_id is None:
            rows = self.conn.execute(
                "SELECT * FROM hypotheses WHERE project_id=? ORDER BY created_at, hypothesis_id",
                (project_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM hypotheses WHERE project_id=? AND design_id=? ORDER BY created_at, hypothesis_id",
                (project_id, design_id),
            ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            try: item["supporting_evidence"] = json.loads(item.get("supporting_evidence") or "[]")
            except (ValueError, TypeError): item["supporting_evidence"] = []
            out.append(item)
        return out

    def link_hypothesis_to_claim(self, project_id, hypothesis_id, claim_id):
        h = self.get_hypothesis(project_id, hypothesis_id)
        ev = h.get("supporting_evidence") or []
        if claim_id not in ev:
            ev.append(claim_id)
        with self.conn:
            self.conn.execute(
                "UPDATE hypotheses SET supporting_evidence=? WHERE hypothesis_id=? AND project_id=?",
                (json.dumps(ev, ensure_ascii=False), hypothesis_id, project_id),
            )
        return self.get_hypothesis(project_id, hypothesis_id)

    def create_experiment_design(
        self, project_id, experiment_id, *, hypothesis_id="", design_type="none",
        treatment_groups=None, control_group="", outcome_measures=None, randomization="",
        blinding="", power="", protocol="", created_by="",
    ) -> dict:
        with self.conn:
            self.conn.execute(
                "INSERT INTO experiment_designs (experiment_id, project_id, hypothesis_id,"
                "  design_type, treatment_groups, control_group, outcome_measures,"
                "  randomization, blinding, power, protocol, created_at, created_by)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (experiment_id, project_id, hypothesis_id, design_type,
                 json.dumps(list(treatment_groups or []), ensure_ascii=False),
                 control_group,
                 json.dumps(list(outcome_measures or []), ensure_ascii=False),
                 randomization, blinding, power, protocol, _now(), created_by),
            )
        return self.get_experiment_design(project_id, experiment_id)

    def get_experiment_design(self, project_id, experiment_id):
        row = self.conn.execute(
            "SELECT * FROM experiment_designs WHERE project_id=? AND experiment_id=?",
            (project_id, experiment_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown experiment design: {experiment_id}")
        item = dict(row)
        try: item["treatment_groups"] = json.loads(item.get("treatment_groups") or "[]")
        except (ValueError, TypeError): item["treatment_groups"] = []
        try: item["outcome_measures"] = json.loads(item.get("outcome_measures") or "[]")
        except (ValueError, TypeError): item["outcome_measures"] = []
        return item

    def list_experiment_designs(self, project_id, *, hypothesis_id=None):
        if hypothesis_id is None:
            rows = self.conn.execute(
                "SELECT * FROM experiment_designs WHERE project_id=? ORDER BY created_at, experiment_id",
                (project_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM experiment_designs WHERE project_id=? AND hypothesis_id=? ORDER BY created_at, experiment_id",
                (project_id, hypothesis_id),
            ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            try: item["treatment_groups"] = json.loads(item.get("treatment_groups") or "[]")
            except (ValueError, TypeError): item["treatment_groups"] = []
            try: item["outcome_measures"] = json.loads(item.get("outcome_measures") or "[]")
            except (ValueError, TypeError): item["outcome_measures"] = []
            out.append(item)
        return out

    def create_research_gap(
        self, project_id, gap_id, *, domain="", description="",
        evidence_covered=None, evidence_missing=None, severity="medium", status="open",
        created_by="",
    ) -> dict:
        with self.conn:
            self.conn.execute(
                "INSERT INTO research_gaps (gap_id, project_id, domain, description,"
                "  evidence_covered, evidence_missing, severity, status, created_at, created_by)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (gap_id, project_id, domain, description,
                 json.dumps(list(evidence_covered or []), ensure_ascii=False),
                 json.dumps(list(evidence_missing or []), ensure_ascii=False),
                 severity, status, _now(), created_by),
            )
        return self.get_research_gap(project_id, gap_id)

    def get_research_gap(self, project_id, gap_id):
        row = self.conn.execute(
            "SELECT * FROM research_gaps WHERE project_id=? AND gap_id=?",
            (project_id, gap_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown research gap: {gap_id}")
        item = dict(row)
        try: item["evidence_covered"] = json.loads(item.get("evidence_covered") or "[]")
        except (ValueError, TypeError): item["evidence_covered"] = []
        try: item["evidence_missing"] = json.loads(item.get("evidence_missing") or "[]")
        except (ValueError, TypeError): item["evidence_missing"] = []
        return item

    def list_research_gaps(self, project_id, *, severity=None, status=None):
        q = "SELECT * FROM research_gaps WHERE project_id=?"
        params = [project_id]
        if severity is not None:
            q += " AND severity=?"
            params.append(severity)
        if status is not None:
            q += " AND status=?"
            params.append(status)
        q += " ORDER BY created_at, gap_id"
        rows = self.conn.execute(q, tuple(params)).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            try: item["evidence_covered"] = json.loads(item.get("evidence_covered") or "[]")
            except (ValueError, TypeError): item["evidence_covered"] = []
            try: item["evidence_missing"] = json.loads(item.get("evidence_missing") or "[]")
            except (ValueError, TypeError): item["evidence_missing"] = []
            out.append(item)
        return out

    # ---------------------------------------------------------------- RC16 data analysis
    def create_analysis_dataset(
        self, project_id, dataset_id, *, name="", kind="csv", path="", sha256="",
        rows_count=0, columns=None, created_by="",
    ) -> dict:
        with self.conn:
            self.conn.execute(
                "INSERT INTO analysis_datasets (dataset_id, project_id, name, kind, path,"
                "  sha256, rows_count, columns_json, created_at, created_by)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (dataset_id, project_id, name, kind, path, sha256, rows_count,
                 json.dumps(list(columns or []), ensure_ascii=False), _now(), created_by),
            )
        return self.get_analysis_dataset(project_id, dataset_id)

    def get_analysis_dataset(self, project_id, dataset_id):
        row = self.conn.execute(
            "SELECT * FROM analysis_datasets WHERE project_id=? AND dataset_id=?",
            (project_id, dataset_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown analysis dataset: {dataset_id}")
        item = dict(row)
        try: item["columns"] = json.loads(item.get("columns_json") or "[]")
        except (ValueError, TypeError): item["columns"] = []
        return item

    def list_analysis_datasets(self, project_id):
        rows = self.conn.execute(
            "SELECT * FROM analysis_datasets WHERE project_id=? ORDER BY created_at, dataset_id",
            (project_id,),
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            try: item["columns"] = json.loads(item.get("columns_json") or "[]")
            except (ValueError, TypeError): item["columns"] = []
            out.append(item)
        return out

    def create_analysis_run(
        self, project_id, run_id, *, dataset_id="", code="", code_sha256="", status="pending",
        result=None, stdout="", stderr="", elapsed_ms=0, reproducibility_key="",
        runner_version="", created_by="",
    ) -> dict:
        with self.conn:
            self.conn.execute(
                "INSERT INTO analysis_runs (run_id, project_id, dataset_id, code, code_sha256,"
                "  status, result_json, stdout, stderr, elapsed_ms, reproducibility_key,"
                "  runner_version, created_at, created_by)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, project_id, dataset_id, code, code_sha256, status,
                 json.dumps(result if result is not None else {}, ensure_ascii=False, default=str),
                 stdout, stderr, int(elapsed_ms), reproducibility_key, runner_version,
                 _now(), created_by),
            )
        return self.get_analysis_run(project_id, run_id)

    def get_analysis_run(self, project_id, run_id):
        row = self.conn.execute(
            "SELECT * FROM analysis_runs WHERE project_id=? AND run_id=?",
            (project_id, run_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown analysis run: {run_id}")
        item = dict(row)
        try: item["result"] = json.loads(item.get("result_json") or "{}")
        except (ValueError, TypeError): item["result"] = {}
        return item

    def list_analysis_runs(self, project_id, *, dataset_id=None):
        if dataset_id is None:
            rows = self.conn.execute(
                "SELECT * FROM analysis_runs WHERE project_id=? ORDER BY created_at, run_id",
                (project_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM analysis_runs WHERE project_id=? AND dataset_id=? ORDER BY created_at, run_id",
                (project_id, dataset_id),
            ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            try: item["result"] = json.loads(item.get("result_json") or "{}")
            except (ValueError, TypeError): item["result"] = {}
            out.append(item)
        return out

    def add_analysis_artifact(
        self, project_id, artifact_id, *, run_id, kind="file", path="", sha256="", size_bytes=0,
    ) -> list[dict]:
        with self.conn:
            self.conn.execute(
                "INSERT INTO analysis_artifacts (artifact_id, project_id, run_id, kind, path,"
                "  sha256, size_bytes, created_at) VALUES (?,?,?,?,?,?,?,?)",
                (artifact_id, project_id, run_id, kind, path, sha256, int(size_bytes), _now()),
            )
        return self.get_analysis_artifact(project_id, artifact_id)

    def get_analysis_artifact(self, project_id, artifact_id):
        row = self.conn.execute(
            "SELECT * FROM analysis_artifacts WHERE project_id=? AND artifact_id=?",
            (project_id, artifact_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown analysis artifact: {artifact_id}")
        return dict(row)

    def list_analysis_artifacts(self, project_id, *, run_id=None):
        if run_id is None:
            rows = self.conn.execute(
                "SELECT * FROM analysis_artifacts WHERE project_id=? ORDER BY created_at, artifact_id",
                (project_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM analysis_artifacts WHERE project_id=? AND run_id=? ORDER BY created_at, artifact_id",
                (project_id, run_id),
            ).fetchall()
        return [dict(r) for r in rows]

