"""Constants and tiny helpers shared by the store modules.

Kept separate so ``store.py`` and its mixins can import the same vocabulary without a
circular import: migrations, the workbench mixin and the Store class all need these.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any


class StoreError(RuntimeError):
    """Raised for store-level misuse that the caller must surface."""


SCHEMA = "rf.task.event.v1"


def _parse_store_ts(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)

#: v11 is the uncommitted RC5.1 cost-guard schema (llm_call_log / budget ledger) and is
#: left untouched. The RC6.1 evidence graph is an additive v12 so the two never collide.
#: v12 is the RC6.1 evidence graph. v13 is RC6.3: a single additive ``extensions`` JSON
#: column on evidence_segments so extraction metadata (method, printed page, paragraph
#: index) can be stored per-evidence without fragmenting the existing schema. v14 is
#: RC6.4: an additive ``claim_verifications`` table holding claim<->evidence *semantic
#: support* verdicts (SUPPORTS / PARTIALLY_SUPPORTS / CONTRADICTS / INSUFFICIENT), kept
#: separate from evidence_verifications so the two verdict vocabularies never collide.
#: v15 is RC6.5: an additive ``review_runs``/``review_findings``/``review_conflicts``
#: triple that persists multi-agent academic review output, keeping every finding tied
#: to a real claim/evidence/source reference and each review as an append-only run.
#: v16 is RC6.6: an additive ``quality_runs``/``quality_scores`` pair that persists
#: deterministic, evidence-backed paper quality scores per dimension, so no score is
#: ever a model-declared number without a rule basis and evidence reference. v17 is
#: RC7: an additive ``workflow_runs``/``workflow_steps``/``workflow_approvals`` triple
#: that persists an end-to-end research pipeline's run, per-stage state (for resume and
#: failure recovery) and user approvals, all bound to a real project. v18 is RC8: an
#: additive ``revision_runs``/``revision_actions``/``revision_versions`` triple that
#: persists an evidence-driven paper revision pass, every action tied to the review finding
#: it addresses and each draft version kept as an append-only chain.
#: v19 is RC9: project management. It strengthens the v2 ``projects`` table with lifecycle
#: metadata (topic, description, discipline, status) and adds a ``project_phases`` /
#: ``project_milestones`` pair for research plans and milestone tracking, all bound to a real
#: project and purely additive so existing RC1–RC8 project rows are never rewritten.
#: v20 is RC9.3: the project knowledge base / literature collection. ``project_collection_items``
#: holds a project's collected literature, deduplicated by DOI (or by normalized title when no DOI
#: exists), with the real verification state mirrored from the evidence graph's source - never a
#: fabricated "verified". Each item can optionally bind to a real evidence ``source_id``.
#: v20 also carries RC9.4's append-only ``project_logs``: the project's real research log, one row
#: per recorded event, never rewritten.
#: v21 is RC9.5: project-level versioning, snapshots and import/export. ``project_snapshots``
#: stores a serialized snapshot of a project's management-layer state so a project can be restored
#: across sessions; the payload carries a content hash so restore/import can be verified.
#: v22 is RC10: productization/release operations. ``backup_runs`` records every SQLite backup the
#: release service performs (backup file, size, row/table counts, integrity verdict, sha256), so a
#: backup is a real, auditable operation rather than a silent file copy. Purely additive.
#: v23 is RC11.4: the durable task engine (checkpoints, idempotency, tool invocations,
#: external effects, event heads) plus the task/event hash-chain columns and guards.
#: v24 is RC12: Research Project Management - project research metadata, project
#: memories, project risks, DAG node control columns and per-run pause flag.
#: v25 is RC13: literature knowledge engine - richer collection metadata (abstract,
#: keywords, citation count, literature type, source trust), literature search history
#: and literature reader notes. Purely additive so RC1-RC12 data is untouched.
#: v26 is RC14: research-grade evidence graph extension - Paper, ResearchQuestion,
#:#: Finding and Contradiction entities plus the paper<->claim and research-question<->claim
#:#: relations and a multi-evidence aggregate verdict table. Purely additive so RC1-RC13
#:#: data is untouched; the existing RC6.1/RC6.4 evidence tables keep their meaning.
#: v27 is RC15: intelligent study design - StudyDesign/Hypothesis/ExperimentDesign/ - Paper, ResearchQuestion,
#: Finding and Contradiction entities plus the paper<->claim and research-question<->claim
#: relations and a multi-evidence aggregate verdict table. Purely additive so RC1-RC13
#: data is untouched; the existing RC6.1/RC6.4 evidence tables keep their meaning.
#: v28 is RC16: data analysis & experiment engine - analysis datasets, runs and artifacts.
#: Purely additive so RC1-RC15 data is untouched.
#: v29 is RC17: thesis writing engine - append-only chapter version history and the writing
#: run records (model/provider/token usage/output hash) behind the thesis writing routes.
#: v30 is RC18: thesis quality gate - append-only gate runs over the draft (verdict, reasons,
#: citation/claim summaries and the linked RC6.6 quality run).
SCHEMA_VERSION = 33

#: A task in one of these states is finished. Nothing may move it again, which
#: is what makes ``failed -> completed`` (RC5's defect) impossible to persist.
TERMINAL_TASK_STATES = frozenset(
    {"completed", "failed", "cancelled", "failed_cancellation", "interrupted"}
)

#: A DAG run in one of these states is finished. Like tasks, a finished DAG run
#: must never be rewritten to a different outcome (``failed -> completed``,
#: ``cancelled -> completed``, ``interrupted -> completed`` are all refused).
TERMINAL_DAG_STATES = frozenset(
    {"completed", "failed", "cancelled", "interrupted", "partial"}
)

#: RC12.5 project long-term memory kinds. Each kind captures one slice of a
#: project's durable context. All of them are strictly project-scoped.
PROJECT_MEMORY_KINDS = frozenset(
    {
        "goal",
        "completed_research",
        "user_preference",
        "hypothesis",
        "confirmed_conclusion",
        "open_question",
        "decision",
        "limitation",
    }
)

#: RC12.3 project risk severity and lifecycle vocabularies.
PROJECT_RISK_SEVERITIES = frozenset({"low", "medium", "high", "critical"})
PROJECT_RISK_STATUSES = frozenset({"open", "mitigated", "accepted", "closed"})


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _json_dumps(value: Any) -> str:
    """Serialize a JSON column with stable key ordering and readable CJK text."""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=isinstance(value, dict))
