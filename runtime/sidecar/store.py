"""SQLite store for the local sidecar (P1: migrations, events, projects, approvals).

The store is the durable side of the local harness. It holds three kinds of data:

* **replay history** (v1) — runs the desktop opened, plus an audit trail;
* **harness state** (v2) — projects, tasks, runs, the event log, artifacts and
  approval decisions;
* **settings** (v2) — small key/value preferences that must survive a restart.

Every schema change is an explicit, reversible migration. ``migrate()`` applies
the missing versions in order; ``migrate(to=1)`` rolls back down to v1. The
event log is keyed ``(task_id, run_id, seq)`` so a reconnecting client can ask
for "everything after seq N" and get a gapless continuation.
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


# SQL for each version. Applied in order; rollback runs the matching "down" list.
MIGRATIONS: dict[int, dict[str, list[str]]] = {
    1: {
        "up": [
            """CREATE TABLE IF NOT EXISTS run_history (
                   run_id TEXT PRIMARY KEY,
                   title TEXT NOT NULL DEFAULT '',
                   opened_at TEXT NOT NULL,
                   open_count INTEGER NOT NULL DEFAULT 1,
                   records INTEGER NOT NULL DEFAULT 0,
                   state TEXT NOT NULL DEFAULT 'unknown'
               )""",
            """CREATE TABLE IF NOT EXISTS audit (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   at TEXT NOT NULL,
                   action TEXT NOT NULL,
                   detail TEXT NOT NULL DEFAULT '{}'
               )""",
        ],
        "down": ["DROP TABLE IF EXISTS audit", "DROP TABLE IF EXISTS run_history"],
    },
    2: {
        "up": [
            """CREATE TABLE IF NOT EXISTS projects (
                   project_id TEXT PRIMARY KEY,
                   name TEXT NOT NULL,
                   root TEXT NOT NULL UNIQUE,
                   archived INTEGER NOT NULL DEFAULT 0,
                   created_at TEXT NOT NULL,
                   updated_at TEXT NOT NULL
               )""",
            """CREATE TABLE IF NOT EXISTS tasks (
                   task_id TEXT PRIMARY KEY,
                   project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
                   title TEXT NOT NULL,
                   state TEXT NOT NULL,
                   kind TEXT NOT NULL DEFAULT 'local-exec',
                   created_at TEXT NOT NULL,
                   updated_at TEXT NOT NULL,
                   cancel_reason TEXT,
                   error TEXT
               )""",
            """CREATE TABLE IF NOT EXISTS runs (
                   run_id TEXT PRIMARY KEY,
                   task_id TEXT NOT NULL REFERENCES tasks(task_id) ON DELETE CASCADE,
                   attempt INTEGER NOT NULL,
                   command TEXT,
                   cwd TEXT,
                   state TEXT NOT NULL,
                   started_at TEXT,
                   finished_at TEXT,
                   exit_code INTEGER,
                   pid INTEGER,
                   error TEXT,
                   UNIQUE(task_id, attempt)
               )""",
            """CREATE TABLE IF NOT EXISTS events (
                   task_id TEXT NOT NULL,
                   run_id TEXT NOT NULL,
                   seq INTEGER NOT NULL,
                   at TEXT NOT NULL,
                   type TEXT NOT NULL,
                   payload TEXT NOT NULL DEFAULT '{}',
                   raw_event_type TEXT,
                   PRIMARY KEY (task_id, run_id, seq)
               )""",
            """CREATE TABLE IF NOT EXISTS artifacts (
                   artifact_id TEXT PRIMARY KEY,
                   project_id TEXT NOT NULL,
                   task_id TEXT,
                   run_id TEXT,
                   rel_path TEXT NOT NULL,
                   mime TEXT,
                   size_bytes INTEGER NOT NULL DEFAULT 0,
                   sha256 TEXT,
                   created_at TEXT NOT NULL,
                   source_event TEXT,
                   UNIQUE(project_id, rel_path, sha256)
               )""",
            """CREATE TABLE IF NOT EXISTS approvals (
                   approval_id TEXT PRIMARY KEY,
                   task_id TEXT NOT NULL,
                   run_id TEXT NOT NULL,
                   kind TEXT NOT NULL,
                   detail TEXT NOT NULL DEFAULT '{}',
                   decision TEXT NOT NULL DEFAULT 'pending',
                   requested_at TEXT NOT NULL,
                   decided_at TEXT,
                   note TEXT
               )""",
            """CREATE TABLE IF NOT EXISTS settings (
                   key TEXT PRIMARY KEY,
                   value TEXT NOT NULL
               )""",
            "CREATE INDEX IF NOT EXISTS idx_events_task_seq ON events(task_id, seq)",
            "CREATE INDEX IF NOT EXISTS idx_runs_task ON runs(task_id)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_runs_task",
            "DROP INDEX IF EXISTS idx_events_task_seq",
            "DROP TABLE IF EXISTS settings",
            "DROP TABLE IF EXISTS approvals",
            "DROP TABLE IF EXISTS artifacts",
            "DROP TABLE IF EXISTS events",
            "DROP TABLE IF EXISTS runs",
            "DROP TABLE IF EXISTS tasks",
            "DROP TABLE IF EXISTS projects",
        ],
    },
    3: {
        "up": [
            "ALTER TABLE runs ADD COLUMN timeout_seconds REAL",
            "ALTER TABLE runs ADD COLUMN duration_ms INTEGER",
            "ALTER TABLE runs ADD COLUMN stdout TEXT",
            "ALTER TABLE runs ADD COLUMN stderr TEXT",
        ],
        "down": [
            "ALTER TABLE runs DROP COLUMN stderr",
            "ALTER TABLE runs DROP COLUMN stdout",
            "ALTER TABLE runs DROP COLUMN duration_ms",
            "ALTER TABLE runs DROP COLUMN timeout_seconds",
        ],
    },
    5: {
        "up": [
            """CREATE TABLE IF NOT EXISTS thesis_projects (
                   project_id TEXT PRIMARY KEY,
                   title TEXT NOT NULL,
                   degree TEXT NOT NULL,
                   discipline TEXT NOT NULL DEFAULT '',
                   school TEXT NOT NULL DEFAULT '',
                   language TEXT NOT NULL DEFAULT 'zh',
                   template TEXT NOT NULL DEFAULT '{}',
                   created_at TEXT NOT NULL,
                   updated_at TEXT NOT NULL
               )""",
            """CREATE TABLE IF NOT EXISTS thesis_chapters (
                   project_id TEXT NOT NULL,
                   chapter_id TEXT NOT NULL,
                   title TEXT NOT NULL,
                   body TEXT NOT NULL DEFAULT '',
                   order_index INTEGER NOT NULL DEFAULT 0,
                   version INTEGER NOT NULL DEFAULT 0,
                   updated_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, chapter_id)
               )""",
            """CREATE TABLE IF NOT EXISTS thesis_documents (
                   project_id TEXT NOT NULL,
                   kind TEXT NOT NULL,
                   doc_id TEXT NOT NULL,
                   body TEXT NOT NULL DEFAULT '{}',
                   created_at TEXT NOT NULL,
                   updated_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, kind, doc_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_thesis_documents_kind ON thesis_documents(project_id, kind)",
        ],
        "down": [
            "DROP TABLE IF EXISTS thesis_documents",
            "DROP TABLE IF EXISTS thesis_chapters",
            "DROP TABLE IF EXISTS thesis_projects",
        ],
    },
    4: {
        "up": [
            """CREATE TABLE IF NOT EXISTS extensions (
                   extension_id TEXT PRIMARY KEY,
                   kind TEXT NOT NULL,
                   name TEXT NOT NULL,
                   version TEXT NOT NULL,
                   hash TEXT NOT NULL,
                   state TEXT NOT NULL,
                   licence TEXT NOT NULL DEFAULT 'unknown',
                   publisher TEXT NOT NULL DEFAULT 'unknown',
                   detail TEXT NOT NULL DEFAULT '{}',
                   installed_at TEXT NOT NULL,
                   updated_at TEXT NOT NULL
               )""",
            "CREATE INDEX IF NOT EXISTS idx_extensions_kind ON extensions(kind)",
        ],
        "down": ["DROP TABLE IF EXISTS extensions"],
    },
    6: {
        "up": [
            """CREATE TABLE IF NOT EXISTS conversations (
                   conversation_id TEXT PRIMARY KEY,
                   project_id TEXT,
                   title TEXT NOT NULL DEFAULT 'New conversation',
                   kind TEXT NOT NULL DEFAULT 'general',
                   created_at TEXT NOT NULL,
                   updated_at TEXT NOT NULL
               )""",
            """CREATE TABLE IF NOT EXISTS conversation_messages (
                   message_id TEXT PRIMARY KEY,
                   conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id) ON DELETE CASCADE,
                   role TEXT NOT NULL,
                   content TEXT NOT NULL DEFAULT '',
                   meta TEXT NOT NULL DEFAULT '{}',
                   created_at TEXT NOT NULL
               )""",
            "CREATE INDEX IF NOT EXISTS idx_conversation_messages_conv ON conversation_messages(conversation_id, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_conversations_project ON conversations(project_id)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_conversations_project",
            "DROP INDEX IF EXISTS idx_conversation_messages_conv",
            "DROP TABLE IF EXISTS conversation_messages",
            "DROP TABLE IF EXISTS conversations",
        ],
    },
    7: {
        "up": [
            """CREATE TABLE IF NOT EXISTS dag_runs (
                   dag_id TEXT PRIMARY KEY,
                   project_id TEXT NOT NULL,
                   kind TEXT NOT NULL DEFAULT 'research',
                   state TEXT NOT NULL DEFAULT 'created',
                   goal TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   updated_at TEXT NOT NULL
               )""",
            """CREATE TABLE IF NOT EXISTS dag_nodes (
                   dag_id TEXT NOT NULL,
                   node_id TEXT NOT NULL,
                   task_id TEXT,
                   run_id TEXT,
                   agent TEXT NOT NULL,
                   title TEXT NOT NULL,
                   depends_on TEXT NOT NULL DEFAULT '[]',
                   prompt TEXT NOT NULL DEFAULT '',
                   state TEXT NOT NULL DEFAULT 'pending',
                   attempts INTEGER NOT NULL DEFAULT 0,
                   error TEXT,
                   dispatched_at TEXT,
                   started_at TEXT,
                   finished_at TEXT,
                   PRIMARY KEY (dag_id, node_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_dag_nodes_dag ON dag_nodes(dag_id)",
            """CREATE TABLE IF NOT EXISTS model_pricing (
                   model TEXT PRIMARY KEY,
                   input_price_per_1k REAL,
                   output_price_per_1k REAL,
                   cache_price_per_1k REAL,
                   currency TEXT NOT NULL DEFAULT 'USD',
                   source TEXT NOT NULL DEFAULT 'unknown',
                   updated_at TEXT NOT NULL
               )""",
        ],
        "down": [
            "DROP TABLE IF EXISTS model_pricing",
            "DROP INDEX IF EXISTS idx_dag_nodes_dag",
            "DROP TABLE IF EXISTS dag_nodes",
            "DROP TABLE IF EXISTS dag_runs",
        ],
    },
    8: {
        "up": [
            "ALTER TABLE dag_runs ADD COLUMN coord_task_id TEXT",
        ],
        "down": [
            "ALTER TABLE dag_runs DROP COLUMN coord_task_id",
        ],
    },
    9: {
        "up": [
            "ALTER TABLE dag_nodes ADD COLUMN output_file TEXT",
        ],
        "down": [
            "ALTER TABLE dag_nodes DROP COLUMN output_file",
        ],
    },
    10: {
        "up": [
            "ALTER TABLE dag_nodes ADD COLUMN expected_output_files TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE dag_nodes ADD COLUMN output_sha256 TEXT",
            "ALTER TABLE dag_nodes ADD COLUMN output_bytes INTEGER",
            "ALTER TABLE dag_nodes ADD COLUMN work_dir TEXT",
            "ALTER TABLE dag_nodes ADD COLUMN error_type TEXT",
            "ALTER TABLE dag_nodes ADD COLUMN error_classification TEXT",
            "ALTER TABLE dag_nodes ADD COLUMN error_traceback TEXT",
            "ALTER TABLE dag_runs ADD COLUMN manifest_path TEXT",
        ],
        "down": [
            "ALTER TABLE dag_runs DROP COLUMN manifest_path",
            "ALTER TABLE dag_nodes DROP COLUMN error_traceback",
            "ALTER TABLE dag_nodes DROP COLUMN error_classification",
            "ALTER TABLE dag_nodes DROP COLUMN error_type",
            "ALTER TABLE dag_nodes DROP COLUMN work_dir",
            "ALTER TABLE dag_nodes DROP COLUMN output_bytes",
            "ALTER TABLE dag_nodes DROP COLUMN output_sha256",
            "ALTER TABLE dag_nodes DROP COLUMN expected_output_files",
        ],
    },
    11: {
        # P0 cost protection: request-level audit plus the budget ledger. Purely
        # additive -- no existing table or column is touched, so a database that
        # has already reached v10 migrates forward without a destructive step.
        "up": [
            """CREATE TABLE IF NOT EXISTS llm_call_log (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   request_id TEXT NOT NULL,
                   trace_id TEXT NOT NULL,
                   dag_id TEXT,
                   task_id TEXT,
                   agent_name TEXT,
                   provider TEXT,
                   model TEXT,
                   created_at TEXT NOT NULL,
                   input_tokens INTEGER NOT NULL DEFAULT 0,
                   output_tokens INTEGER NOT NULL DEFAULT 0,
                   cached_tokens INTEGER NOT NULL DEFAULT 0,
                   estimated_cost REAL,
                   actual_cost REAL,
                   latency_ms INTEGER,
                   http_status TEXT,
                   retry_count INTEGER NOT NULL DEFAULT 0,
                   status TEXT NOT NULL DEFAULT 'ok',
                   reason TEXT
               )""",
            "CREATE INDEX IF NOT EXISTS idx_llm_call_log_task ON llm_call_log(task_id, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_llm_call_log_dag ON llm_call_log(dag_id)",
            """CREATE TABLE IF NOT EXISTS budget_ledger (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   at TEXT NOT NULL,
                   day TEXT NOT NULL,
                   scope TEXT NOT NULL,
                   task_id TEXT,
                   ref_id TEXT NOT NULL DEFAULT '',
                   action TEXT NOT NULL,
                   amount_cny REAL NOT NULL DEFAULT 0,
                   tokens INTEGER NOT NULL DEFAULT 0,
                   note TEXT
               )""",
            "CREATE INDEX IF NOT EXISTS idx_budget_ledger_day ON budget_ledger(day, scope)",
            "CREATE INDEX IF NOT EXISTS idx_budget_ledger_task ON budget_ledger(task_id)",
            """CREATE TABLE IF NOT EXISTS budget_state (
                   day TEXT PRIMARY KEY,
                   daily_spent_cny REAL NOT NULL DEFAULT 0,
                   daily_spent_tokens INTEGER NOT NULL DEFAULT 0,
                   circuit_state TEXT NOT NULL DEFAULT 'CLOSED',
                   warned_at TEXT,
                   updated_at TEXT NOT NULL
               )""",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_budget_ledger_day",
            "DROP INDEX IF EXISTS idx_budget_ledger_task",
            "DROP TABLE IF EXISTS budget_state",
            "DROP TABLE IF EXISTS budget_ledger",
            "DROP INDEX IF EXISTS idx_llm_call_log_dag",
            "DROP INDEX IF EXISTS idx_llm_call_log_task",
            "DROP TABLE IF EXISTS llm_call_log",
        ],
    },
    12: {
        # RC6.1: Evidence Graph. Purely additive - no existing table, column or row is
        # touched. Every new table is CREATE IF NOT EXISTS, so re-running the migration
        # against an already-upgraded database is a no-op (idempotent). The legacy
        # backfill (legacy_evidence_claims) reads the pre-existing JSON-in-body evidence
        # and copies it forward, marking each row's migration state instead of dropping it.
        "up": [
            """CREATE TABLE IF NOT EXISTS evidence_claims (
                   claim_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   text TEXT NOT NULL,
                   kind TEXT NOT NULL DEFAULT 'statement',
                   confidence REAL NOT NULL DEFAULT 0.0,
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, claim_id)
               )""",
            """CREATE TABLE IF NOT EXISTS evidence_sources (
                   source_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   kind TEXT NOT NULL,
                   title TEXT NOT NULL DEFAULT '',
                   authors TEXT NOT NULL DEFAULT '[]',
                   doi TEXT NOT NULL DEFAULT '',
                   url TEXT NOT NULL DEFAULT '',
                   year INTEGER,
                   doi_verification TEXT NOT NULL DEFAULT 'unverified',
                   doi_verified_at TEXT NOT NULL DEFAULT '',
                   doi_source TEXT NOT NULL DEFAULT '',
                   confidence REAL NOT NULL DEFAULT 0.0,
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, source_id)
               )""",
            """CREATE TABLE IF NOT EXISTS evidence_segments (
                   evidence_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   quote TEXT NOT NULL DEFAULT '',
                   quote_sha256 TEXT NOT NULL DEFAULT '',
                   confidence REAL NOT NULL DEFAULT 0.0,
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, evidence_id)
               )""",
            """CREATE TABLE IF NOT EXISTS evidence_locators (
                   locator_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   source_id TEXT NOT NULL,
                   kind TEXT NOT NULL,
                   page INTEGER,
                   section TEXT NOT NULL DEFAULT '',
                   ref TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, locator_id)
               )""",
            """CREATE TABLE IF NOT EXISTS evidence_citations (
                   citation_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   claim_id TEXT NOT NULL,
                   source_id TEXT NOT NULL,
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, citation_id)
               )""",
            """CREATE TABLE IF NOT EXISTS evidence_claim_evidence (
                   project_id TEXT NOT NULL,
                   claim_id TEXT NOT NULL,
                   evidence_id TEXT NOT NULL,
                   support TEXT NOT NULL,
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, claim_id, evidence_id)
               )""",
            """CREATE TABLE IF NOT EXISTS evidence_evidence_source (
                   project_id TEXT NOT NULL,
                   evidence_id TEXT NOT NULL,
                   source_id TEXT NOT NULL,
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, evidence_id, source_id)
               )""",
            """CREATE TABLE IF NOT EXISTS evidence_evidence_locator (
                   project_id TEXT NOT NULL,
                   evidence_id TEXT NOT NULL,
                   locator_id TEXT NOT NULL,
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, evidence_id, locator_id)
               )""",
            """CREATE TABLE IF NOT EXISTS evidence_verifications (
                   verification_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   claim_id TEXT NOT NULL DEFAULT '',
                   evidence_id TEXT NOT NULL,
                   status TEXT NOT NULL,
                   method TEXT NOT NULL,
                   detail TEXT NOT NULL DEFAULT '{}',
                   verifier TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, verification_id)
               )""",
            """CREATE TABLE IF NOT EXISTS legacy_evidence_claims (
                   project_id TEXT NOT NULL,
                   doc_id TEXT NOT NULL,
                   claim_id TEXT NOT NULL,
                   text TEXT NOT NULL,
                   body TEXT NOT NULL,
                   mapped INTEGER NOT NULL DEFAULT 0,
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, doc_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_evidence_claims_project ON evidence_claims(project_id)",
            "CREATE INDEX IF NOT EXISTS idx_evidence_sources_project ON evidence_sources(project_id)",
            "CREATE INDEX IF NOT EXISTS idx_evidence_sources_doi ON evidence_sources(project_id, doi)",
            "CREATE INDEX IF NOT EXISTS idx_evidence_segments_project ON evidence_segments(project_id)",
            "CREATE INDEX IF NOT EXISTS idx_evidence_locators_source ON evidence_locators(project_id, source_id)",
            "CREATE INDEX IF NOT EXISTS idx_evidence_claim_evidence_claim ON evidence_claim_evidence(project_id, claim_id)",
            "CREATE INDEX IF NOT EXISTS idx_evidence_claim_evidence_evd ON evidence_claim_evidence(project_id, evidence_id)",
            "CREATE INDEX IF NOT EXISTS idx_evidence_evidence_source_evd ON evidence_evidence_source(project_id, evidence_id)",
            "CREATE INDEX IF NOT EXISTS idx_evidence_evidence_locator_evd ON evidence_evidence_locator(project_id, evidence_id)",
            "CREATE INDEX IF NOT EXISTS idx_evidence_verifications_claim ON evidence_verifications(project_id, claim_id)",
            "CREATE INDEX IF NOT EXISTS idx_legacy_evidence_claims_project ON legacy_evidence_claims(project_id)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_legacy_evidence_claims_project",
            "DROP TABLE IF EXISTS legacy_evidence_claims",
            "DROP INDEX IF EXISTS idx_evidence_verifications_claim",
            "DROP INDEX IF EXISTS idx_evidence_evidence_locator_evd",
            "DROP INDEX IF EXISTS idx_evidence_evidence_source_evd",
            "DROP INDEX IF EXISTS idx_evidence_claim_evidence_evd",
            "DROP INDEX IF EXISTS idx_evidence_claim_evidence_claim",
            "DROP INDEX IF EXISTS idx_evidence_locators_source",
            "DROP INDEX IF EXISTS idx_evidence_segments_project",
            "DROP INDEX IF EXISTS idx_evidence_sources_doi",
            "DROP INDEX IF EXISTS idx_evidence_sources_project",
            "DROP INDEX IF EXISTS idx_evidence_claims_project",
            "DROP TABLE IF EXISTS evidence_verifications",
            "DROP TABLE IF EXISTS evidence_evidence_locator",
            "DROP TABLE IF EXISTS evidence_evidence_source",
            "DROP TABLE IF EXISTS evidence_claim_evidence",
            "DROP TABLE IF EXISTS evidence_citations",
            "DROP TABLE IF EXISTS evidence_locators",
            "DROP TABLE IF EXISTS evidence_segments",
            "DROP TABLE IF EXISTS evidence_sources",
            "DROP TABLE IF EXISTS evidence_claims",
        ],
    },
    13: {
        # RC6.3: Evidence extraction grounding. Purely additive -- two new JSON columns, no
        # existing column or row is touched. evidence_segments.extensions holds per-fragment
        # extraction metadata (extraction_method, printed_page_number, paragraph_index,
        # normalized_text); evidence_sources.extensions holds document-level anchors
        # (document_sha256, document_bytes, pages) so a PDF Source can be keyed by its hash.
        "up": [
            "ALTER TABLE evidence_segments ADD COLUMN extensions TEXT NOT NULL DEFAULT '{}'",
            "ALTER TABLE evidence_sources ADD COLUMN extensions TEXT NOT NULL DEFAULT '{}'",
        ],
        "down": [
            "ALTER TABLE evidence_sources DROP COLUMN extensions",
            "ALTER TABLE evidence_segments DROP COLUMN extensions",
        ],
    },
    14: {
        # RC6.4: Claim Verification Engine. Purely additive - one new table, no existing
        # table, column or row is touched. ``claim_verifications`` records a *semantic
        # support* verdict between a Claim and an Evidence fragment, which is a different
        # question from evidence_verifications' evidence-authenticity status, so the two
        # verdict vocabularies are deliberately kept in separate append-only tables. Each
        # record stores the verdict, the reason, the evidence quote, the source/locator refs,
        # the verification time and the rule/model version; history is never overwritten.
        "up": [
            """CREATE TABLE IF NOT EXISTS claim_verifications (
                   verification_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   claim_id TEXT NOT NULL,
                   evidence_id TEXT NOT NULL,
                   source_id TEXT NOT NULL DEFAULT '',
                   locator_id TEXT NOT NULL DEFAULT '',
                   result TEXT NOT NULL,
                   reason TEXT NOT NULL DEFAULT '',
                   evidence_quote TEXT NOT NULL DEFAULT '',
                   analysis TEXT NOT NULL DEFAULT '{}',
                   rule_version TEXT NOT NULL DEFAULT '',
                   model TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, verification_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_claim_verifications_claim ON claim_verifications(project_id, claim_id)",
            "CREATE INDEX IF NOT EXISTS idx_claim_verifications_evidence ON claim_verifications(project_id, evidence_id)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_claim_verifications_evidence",
            "DROP INDEX IF EXISTS idx_claim_verifications_claim",
            "DROP TABLE IF EXISTS claim_verifications",
        ],
    },
    15: {
        # RC6.5: Multi-agent academic review. Purely additive - three new tables, no existing
        # table, column or row is touched. ``review_runs`` is one review pass; ``review_findings``
        # holds each reviewer's issue, always bound to a real claim_id/evidence_id/source_id and
        # carrying the evidence quote it cites; ``review_conflicts`` records where two reviewers
        # disagree on the same claim and is left for a human to adjudicate rather than being
        # resolved by a majority vote. Every review is an append-only run, so history is never
        # overwritten.
        "up": [
            """CREATE TABLE IF NOT EXISTS review_runs (
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   paper_ref TEXT NOT NULL DEFAULT '',
                   state TEXT NOT NULL DEFAULT 'running',
                   reviewer_count INTEGER NOT NULL DEFAULT 0,
                   finding_count INTEGER NOT NULL DEFAULT 0,
                   conflict_count INTEGER NOT NULL DEFAULT 0,
                   created_at TEXT NOT NULL,
                   finished_at TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, run_id)
               )""",
            """CREATE TABLE IF NOT EXISTS review_findings (
                   finding_id TEXT NOT NULL,
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   reviewer TEXT NOT NULL,
                   category TEXT NOT NULL,
                   severity TEXT NOT NULL,
                   message TEXT NOT NULL,
                   claim_id TEXT NOT NULL DEFAULT '',
                   evidence_id TEXT NOT NULL DEFAULT '',
                   source_id TEXT NOT NULL DEFAULT '',
                   evidence_ref TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, finding_id)
               )""",
            """CREATE TABLE IF NOT EXISTS review_conflicts (
                   conflict_id TEXT NOT NULL,
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   claim_id TEXT NOT NULL DEFAULT '',
                   reviewers TEXT NOT NULL DEFAULT '[]',
                   description TEXT NOT NULL,
                   state TEXT NOT NULL DEFAULT 'open',
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, conflict_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_review_findings_run ON review_findings(project_id, run_id)",
            "CREATE INDEX IF NOT EXISTS idx_review_conflicts_run ON review_conflicts(project_id, run_id)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_review_conflicts_run",
            "DROP INDEX IF EXISTS idx_review_findings_run",
            "DROP TABLE IF EXISTS review_conflicts",
            "DROP TABLE IF EXISTS review_findings",
            "DROP TABLE IF EXISTS review_runs",
        ],
    },
    16: {
        # RC6.6: Research Quality Evaluation. Purely additive - two new tables, no existing
        # table, column or row is touched. ``quality_runs`` is one evaluation pass;
        # ``quality_scores`` holds one row per dimension, each with its score, the rule basis,
        # the real evidence references it was computed from, and a risk level. Dimensions that
        # cannot be computed from the graph are recorded with a REQUIRES_ASSESSMENT note instead
        # of an invented number, and every run is append-only.
        "up": [
            """CREATE TABLE IF NOT EXISTS quality_runs (
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   paper_ref TEXT NOT NULL DEFAULT '',
                   overall_risk TEXT NOT NULL DEFAULT 'unknown',
                   computable_score REAL,
                   dimension_count INTEGER NOT NULL DEFAULT 0,
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, run_id)
               )""",
            """CREATE TABLE IF NOT EXISTS quality_scores (
                   score_id TEXT NOT NULL,
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   dimension TEXT NOT NULL,
                   score REAL,
                   max_score REAL NOT NULL DEFAULT 100.0,
                   basis TEXT NOT NULL DEFAULT '',
                   evidence_refs TEXT NOT NULL DEFAULT '[]',
                   risk TEXT NOT NULL DEFAULT 'unknown',
                   note TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, score_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_quality_scores_run ON quality_scores(project_id, run_id)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_quality_scores_run",
            "DROP TABLE IF EXISTS quality_scores",
            "DROP TABLE IF EXISTS quality_runs",
        ],
    },
    17: {
        # RC7: Research Workflow Automation. Purely additive - three new tables, no existing
        # table, column or row is touched. ``workflow_runs`` is one end-to-end pipeline run;
        # ``workflow_steps`` records each stage's state, attempts and output so a run can be
        # resumed after a crash and a failed stage can be retried; ``workflow_approvals``
        # records the user's approval decision before the draft stage. Every row is bound to a
        # real project id.
        "up": [
            """CREATE TABLE IF NOT EXISTS workflow_runs (
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   topic TEXT NOT NULL DEFAULT '',
                   state TEXT NOT NULL DEFAULT 'pending',
                   current_stage TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   finished_at TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, run_id)
               )""",
            """CREATE TABLE IF NOT EXISTS workflow_steps (
                   step_id TEXT NOT NULL,
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   stage TEXT NOT NULL,
                   state TEXT NOT NULL DEFAULT 'pending',
                   attempts INTEGER NOT NULL DEFAULT 0,
                   output_path TEXT NOT NULL DEFAULT '',
                   error TEXT NOT NULL DEFAULT '',
                   started_at TEXT NOT NULL DEFAULT '',
                   finished_at TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, step_id)
               )""",
            """CREATE TABLE IF NOT EXISTS workflow_approvals (
                   approval_id TEXT NOT NULL,
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   stage TEXT NOT NULL,
                   decision TEXT NOT NULL,
                   decided_by TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, approval_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_workflow_steps_run ON workflow_steps(project_id, run_id)",
            "CREATE INDEX IF NOT EXISTS idx_workflow_approvals_run ON workflow_approvals(project_id, run_id)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_workflow_approvals_run",
            "DROP INDEX IF EXISTS idx_workflow_steps_run",
            "DROP TABLE IF EXISTS workflow_approvals",
            "DROP TABLE IF EXISTS workflow_steps",
            "DROP TABLE IF EXISTS workflow_runs",
        ],
    },
    18: {
        # RC8: Intelligent Paper Revision. Purely additive - three new tables, no existing
        # table, column or row is touched. ``revision_runs`` is one revision pass over a
        # review run; ``revision_actions`` records each deterministic edit with the review
        # finding it addresses, the anchored before/after text, and the claim it touches;
        # ``revision_versions`` keeps the draft versions as an append-only chain so the
        # original is never overwritten. Revisions are annotation/clarification/flag only -
        # no table here can record a data or evidence fabrication.
        "up": [
            """CREATE TABLE IF NOT EXISTS revision_runs (
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   review_run_id TEXT NOT NULL DEFAULT '',
                   state TEXT NOT NULL DEFAULT 'running',
                   version_count INTEGER NOT NULL DEFAULT 0,
                   created_at TEXT NOT NULL,
                   finished_at TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, run_id)
               )""",
            """CREATE TABLE IF NOT EXISTS revision_actions (
                   action_id TEXT NOT NULL,
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   finding_id TEXT NOT NULL DEFAULT '',
                   claim_id TEXT NOT NULL DEFAULT '',
                   category TEXT NOT NULL DEFAULT '',
                   action_type TEXT NOT NULL,
                   target_section TEXT NOT NULL DEFAULT '',
                   before_text TEXT NOT NULL DEFAULT '',
                   after_text TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, action_id)
               )""",
            """CREATE TABLE IF NOT EXISTS revision_versions (
                   version_id TEXT NOT NULL,
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   content_sha256 TEXT NOT NULL,
                   content TEXT NOT NULL DEFAULT '',
                   version_index INTEGER NOT NULL DEFAULT 0,
                   parent_version_id TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, version_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_revision_actions_run ON revision_actions(project_id, run_id)",
            "CREATE INDEX IF NOT EXISTS idx_revision_versions_run ON revision_versions(project_id, run_id)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_revision_versions_run",
            "DROP INDEX IF EXISTS idx_revision_actions_run",
            "DROP TABLE IF EXISTS revision_versions",
            "DROP TABLE IF EXISTS revision_actions",
            "DROP TABLE IF EXISTS revision_runs",
        ],
    },
    19: {
        # RC9.1 + RC9.2: Research Project Management. Purely additive. The v2 ``projects``
        # table gains lifecycle metadata columns (topic/description/discipline/status) via
        # ALTER TABLE ADD COLUMN - existing rows get safe defaults and are never rewritten,
        # so RC1-RC8 project data is preserved. ``project_phases`` breaks a project's research
        # plan into ordered phases; ``project_milestones`` defines milestones inside a phase
        # with an achievement state and an optional alignment to a real RC7 workflow stage, so
        # a milestone is always tied to a project (and optionally a real workflow stage) rather
        # than a free-floating claim.
        "up": [
            "ALTER TABLE projects ADD COLUMN topic TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE projects ADD COLUMN description TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE projects ADD COLUMN discipline TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE projects ADD COLUMN status TEXT NOT NULL DEFAULT 'active'",
            "ALTER TABLE projects ADD COLUMN completed_at TEXT NOT NULL DEFAULT ''",
            """CREATE TABLE IF NOT EXISTS project_phases (
                   project_id TEXT NOT NULL,
                   phase_id TEXT NOT NULL,
                   title TEXT NOT NULL,
                   description TEXT NOT NULL DEFAULT '',
                   order_index INTEGER NOT NULL DEFAULT 0,
                   status TEXT NOT NULL DEFAULT 'pending',
                   created_at TEXT NOT NULL,
                   updated_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, phase_id)
               )""",
            """CREATE TABLE IF NOT EXISTS project_milestones (
                   project_id TEXT NOT NULL,
                   milestone_id TEXT NOT NULL,
                   phase_id TEXT NOT NULL DEFAULT '',
                   title TEXT NOT NULL,
                   description TEXT NOT NULL DEFAULT '',
                   workflow_stage TEXT NOT NULL DEFAULT '',
                   depends_on TEXT NOT NULL DEFAULT '[]',
                   status TEXT NOT NULL DEFAULT 'pending',
                   achieved_at TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   updated_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, milestone_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_project_phases_project ON project_phases(project_id, order_index)",
            "CREATE INDEX IF NOT EXISTS idx_project_milestones_project ON project_milestones(project_id, status)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_project_milestones_project",
            "DROP INDEX IF EXISTS idx_project_phases_project",
            "DROP TABLE IF EXISTS project_milestones",
            "DROP TABLE IF EXISTS project_phases",
            "ALTER TABLE projects DROP COLUMN completed_at",
            "ALTER TABLE projects DROP COLUMN status",
            "ALTER TABLE projects DROP COLUMN discipline",
            "ALTER TABLE projects DROP COLUMN description",
            "ALTER TABLE projects DROP COLUMN topic",
        ],
    },
    20: {
        # RC9.3: Research Project Management - project knowledge base / literature collection.
        # Purely additive: one new table, no existing table, column or row is touched. A collection
        # item is deduplicated per project by DOI (normalized) or, when no DOI is present, by a
        # normalized title. ``verification_state`` mirrors the evidence graph source's real
        # doi_verification - it is recorded as given, never upgraded to "verified" on its own.
        "up": [
            """CREATE TABLE IF NOT EXISTS project_logs (
                   project_id TEXT NOT NULL,
                   entry_id TEXT NOT NULL,
                   event TEXT NOT NULL,
                   message TEXT NOT NULL DEFAULT '',
                   detail TEXT NOT NULL DEFAULT '{}',
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, entry_id)
               )""",
            """CREATE TABLE IF NOT EXISTS project_collection_items (
                   project_id TEXT NOT NULL,
                   item_id TEXT NOT NULL,
                   title TEXT NOT NULL DEFAULT '',
                   authors TEXT NOT NULL DEFAULT '[]',
                   doi TEXT NOT NULL DEFAULT '',
                   doi_normalized TEXT NOT NULL DEFAULT '',
                   title_normalized TEXT NOT NULL DEFAULT '',
                   year INTEGER,
                   url TEXT NOT NULL DEFAULT '',
                   source_id TEXT NOT NULL DEFAULT '',
                   tags TEXT NOT NULL DEFAULT '[]',
                   verification_state TEXT NOT NULL DEFAULT 'unverified',
                   created_at TEXT NOT NULL,
                   updated_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, item_id)
               )""",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_collection_doi ON project_collection_items(project_id, doi_normalized) WHERE doi_normalized != ''",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_collection_title ON project_collection_items(project_id, title_normalized) WHERE doi_normalized = ''",
            "CREATE INDEX IF NOT EXISTS idx_collection_project ON project_collection_items(project_id, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_project_logs_project ON project_logs(project_id, created_at)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_collection_project",
            "DROP INDEX IF EXISTS idx_collection_title",
            "DROP INDEX IF EXISTS idx_collection_doi",
            "DROP INDEX IF EXISTS idx_project_logs_project",
            "DROP TABLE IF EXISTS project_collection_items",
            "DROP TABLE IF EXISTS project_logs",
        ],
    },
    21: {
        # RC9.5: Research Project Management - project snapshots for versioning / multi-session
        # restore and import/export. Purely additive: one new table, no existing table, column or
        # row is touched. A snapshot is a serialized, hashed capture of a project's management-layer
        # state (metadata, phases, milestones, collection, logs); restore verifies the hash before
        # applying and refuses to overwrite an existing project unless explicitly asked.
        "up": [
            """CREATE TABLE IF NOT EXISTS project_snapshots (
                   project_id TEXT NOT NULL,
                   snapshot_id TEXT NOT NULL,
                   snapshot_for TEXT NOT NULL DEFAULT '',
                   payload TEXT NOT NULL,
                   content_sha256 TEXT NOT NULL,
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, snapshot_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_project_snapshots_project ON project_snapshots(project_id, created_at)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_project_snapshots_project",
            "DROP TABLE IF EXISTS project_snapshots",
        ],
    },
    22: {
        # RC10: Productization & Release - release operations. Purely additive: one new table,
        # no existing table, column or row is touched. Every SQLite backup the release service
        # makes is recorded here with its size, row/table counts, integrity verdict and sha256,
        # so "we backed up" is a real, verifiable record and restores point at a checked artifact.
        "up": [
            """CREATE TABLE IF NOT EXISTS backup_runs (
                   run_id TEXT PRIMARY KEY,
                   created_at TEXT NOT NULL,
                   database_path TEXT NOT NULL,
                   file_path TEXT NOT NULL,
                   byte_size INTEGER NOT NULL DEFAULT 0,
                   table_count INTEGER NOT NULL DEFAULT 0,
                   row_count INTEGER NOT NULL DEFAULT 0,
                   integrity TEXT NOT NULL DEFAULT '',
                   sha256 TEXT NOT NULL DEFAULT '',
                   schema_version INTEGER NOT NULL DEFAULT 0,
                   status TEXT NOT NULL DEFAULT 'ok',
                   note TEXT NOT NULL DEFAULT ''
               )""",
            "CREATE INDEX IF NOT EXISTS idx_backup_runs_created ON backup_runs(created_at)",
            "CREATE INDEX IF NOT EXISTS idx_backup_runs_status ON backup_runs(status)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_backup_runs_status",
            "DROP INDEX IF EXISTS idx_backup_runs_created",
            "DROP TABLE IF EXISTS backup_runs",
        ],
    },
    23: {
        # RC11.4: durable task engine (V2 P3). Purely additive: new tables,
        # new task columns, new event hash columns, immutability triggers. The
        # task/event columns are added by ``_apply_v23_durable_schema`` because
        # SQLite has no ``ADD COLUMN IF NOT EXISTS``; the guarded Python helper
        # is idempotent. No existing table, column or row is dropped or rewritten.
        "up": [
            """CREATE TABLE IF NOT EXISTS task_checkpoints (
                   checkpoint_id TEXT PRIMARY KEY,
                   task_id TEXT NOT NULL,
                   run_id TEXT NOT NULL DEFAULT '',
                   attempt INTEGER NOT NULL DEFAULT 0,
                   version INTEGER NOT NULL,
                   event_seq INTEGER NOT NULL DEFAULT 0,
                   durable_state TEXT NOT NULL,
                   payload TEXT NOT NULL DEFAULT '{}',
                   sha256 TEXT NOT NULL,
                   created_at TEXT NOT NULL,
                   valid INTEGER NOT NULL DEFAULT 1,
                   UNIQUE(task_id, version)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_task_checkpoints_task ON task_checkpoints(task_id, version DESC)",
            """CREATE TABLE IF NOT EXISTS task_idempotency (
                   project_id TEXT NOT NULL,
                   idempotency_key TEXT NOT NULL,
                   task_id TEXT NOT NULL,
                   request_hash TEXT NOT NULL,
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, idempotency_key)
               )""",
            """CREATE TABLE IF NOT EXISTS tool_invocations (
                   invocation_id TEXT PRIMARY KEY,
                   task_id TEXT NOT NULL,
                   run_id TEXT NOT NULL DEFAULT '',
                   attempt INTEGER NOT NULL DEFAULT 0,
                   tool_name TEXT NOT NULL,
                   args_hash TEXT NOT NULL,
                   status TEXT NOT NULL,
                   result_hash TEXT,
                   error TEXT,
                   created_at TEXT NOT NULL,
                   updated_at TEXT NOT NULL,
                   UNIQUE(task_id, attempt, tool_name, args_hash)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_tool_invocations_task ON tool_invocations(task_id, attempt)",
            """CREATE TABLE IF NOT EXISTS external_effects (
                   effect_id TEXT PRIMARY KEY,
                   task_id TEXT NOT NULL,
                   invocation_id TEXT,
                   effect_key TEXT NOT NULL,
                   provider TEXT NOT NULL DEFAULT '',
                   status TEXT NOT NULL,
                   evidence TEXT NOT NULL DEFAULT '{}',
                   created_at TEXT NOT NULL,
                   updated_at TEXT NOT NULL,
                   reconciled_at TEXT,
                   UNIQUE(task_id, effect_key)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_external_effects_task ON external_effects(task_id, status)",
            """CREATE TABLE IF NOT EXISTS event_heads (
                   task_id TEXT PRIMARY KEY,
                   seq INTEGER NOT NULL,
                   event_id TEXT NOT NULL,
                   content_hash TEXT NOT NULL,
                   updated_at TEXT NOT NULL
               )""",
            """CREATE TABLE IF NOT EXISTS schema_migration_meta (
                   key TEXT PRIMARY KEY,
                   value TEXT NOT NULL
               )""",
        ],
        "down": [
            "DROP TRIGGER IF EXISTS events_no_update",
            "DROP TRIGGER IF EXISTS events_no_delete",
            "DROP TRIGGER IF EXISTS tool_invocations_no_delete",
            "DROP TRIGGER IF EXISTS tool_invocations_no_reclassify",
            "DROP TRIGGER IF EXISTS external_effects_no_delete",
            "DROP TRIGGER IF EXISTS external_effects_no_reclassify",
            "DROP TABLE IF EXISTS event_heads",
            "DROP INDEX IF EXISTS idx_external_effects_task",
            "DROP TABLE IF EXISTS external_effects",
            "DROP INDEX IF EXISTS idx_tool_invocations_task",
            "DROP TABLE IF EXISTS tool_invocations",
            "DROP TABLE IF EXISTS task_idempotency",
            "DROP INDEX IF EXISTS idx_task_checkpoints_task",
            "DROP TABLE IF EXISTS task_checkpoints",
        ],
    },
    24: {
        # RC12: Research Project Management. Purely additive - every statement is either
        # CREATE TABLE IF NOT EXISTS or ALTER TABLE ... ADD COLUMN, so an already-upgraded
        # database is a no-op and existing rows are never touched.
        #
        # RC12.1 expands the project record: research questions, scope, method, tags,
        # members, config and a project-scoped memory block. All of these are optional
        # (DEFAULT '' / '[]') so rows written by RC1-RC11 keep reading exactly as before.
        #
        # RC12.4 adds the DAG node control surface: priority, assignment, approval gating
        # and per-node output/log references. RC12.3 adds per-project risk records.
        "up": [
            "ALTER TABLE projects ADD COLUMN research_questions TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE projects ADD COLUMN scope TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE projects ADD COLUMN method TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE projects ADD COLUMN tags TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE projects ADD COLUMN members TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE projects ADD COLUMN config TEXT NOT NULL DEFAULT '{}'",
            "ALTER TABLE projects ADD COLUMN goals TEXT NOT NULL DEFAULT '[]'",
            """CREATE TABLE IF NOT EXISTS project_memories (
                   project_id TEXT NOT NULL,
                   memory_id TEXT NOT NULL,
                   kind TEXT NOT NULL,
                   title TEXT NOT NULL DEFAULT '',
                   body TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   updated_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, memory_id)
               )""",
            """CREATE TABLE IF NOT EXISTS project_risks (
                   project_id TEXT NOT NULL,
                   risk_id TEXT NOT NULL,
                   title TEXT NOT NULL,
                   detail TEXT NOT NULL DEFAULT '',
                   severity TEXT NOT NULL DEFAULT 'medium',
                   status TEXT NOT NULL DEFAULT 'open',
                   created_at TEXT NOT NULL,
                   updated_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, risk_id)
               )""",
            "ALTER TABLE dag_nodes ADD COLUMN priority INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE dag_nodes ADD COLUMN assignee TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE dag_nodes ADD COLUMN requires_approval INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE dag_nodes ADD COLUMN approval_state TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE dag_nodes ADD COLUMN outputs TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE dag_nodes ADD COLUMN log_path TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE dag_runs ADD COLUMN paused INTEGER NOT NULL DEFAULT 0",
            "CREATE INDEX IF NOT EXISTS idx_project_memories_project ON project_memories(project_id, kind)",
            "CREATE INDEX IF NOT EXISTS idx_project_risks_project ON project_risks(project_id, status)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_project_risks_project",
            "DROP INDEX IF EXISTS idx_project_memories_project",
            "DROP TABLE IF EXISTS project_risks",
            "DROP TABLE IF EXISTS project_memories",
            "ALTER TABLE dag_runs DROP COLUMN paused",
            "ALTER TABLE dag_nodes DROP COLUMN log_path",
            "ALTER TABLE dag_nodes DROP COLUMN outputs",
            "ALTER TABLE dag_nodes DROP COLUMN approval_state",
            "ALTER TABLE dag_nodes DROP COLUMN requires_approval",
            "ALTER TABLE dag_nodes DROP COLUMN assignee",
            "ALTER TABLE dag_nodes DROP COLUMN priority",
            "ALTER TABLE projects DROP COLUMN goals",
            "ALTER TABLE projects DROP COLUMN config",
            "ALTER TABLE projects DROP COLUMN members",
            "ALTER TABLE projects DROP COLUMN tags",
            "ALTER TABLE projects DROP COLUMN method",
            "ALTER TABLE projects DROP COLUMN scope",
            "ALTER TABLE projects DROP COLUMN research_questions",
        ],
    },
    25: {
        # RC13: Literature Knowledge Engine. Purely additive - every statement is either
        # CREATE TABLE IF NOT EXISTS or ALTER TABLE ... ADD COLUMN, so an already-upgraded
        # database is a no-op and existing rows (RC1-RC12) are never touched.
        #
        # RC13.2 expands the literature collection record so a collected work carries the
        # full metadata surface: abstract, keywords, citation count, literature type, the
        # originating data source and a data-source trust level. All optional (DEFAULT ''
        # / '[]' / 0) so rows written before RC13 keep reading exactly as before.
        #
        # RC13.3 records every literature search (strategy, providers, results, timing) so a
        # retrieval is reproducible and auditable rather than a throwaway request.
        #
        # RC13.5/RC13.6 keep per-work reader notes that are always scoped to a project and
        # a collection item, so two projects can never observe each other's notes.
        "up": [
            "ALTER TABLE project_collection_items ADD COLUMN abstract TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE project_collection_items ADD COLUMN keywords TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE project_collection_items ADD COLUMN citation_count INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE project_collection_items ADD COLUMN literature_type TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE project_collection_items ADD COLUMN data_source TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE project_collection_items ADD COLUMN source_trust TEXT NOT NULL DEFAULT 'unknown'",
            "ALTER TABLE project_collection_items ADD COLUMN quality_score REAL NOT NULL DEFAULT 0.0",
            """CREATE TABLE IF NOT EXISTS literature_search_history (
                    project_id TEXT NOT NULL,
                    search_id TEXT NOT NULL,
                    query TEXT NOT NULL DEFAULT '',
                    strategy TEXT NOT NULL DEFAULT 'keyword',
                    providers TEXT NOT NULL DEFAULT '[]',
                    filters TEXT NOT NULL DEFAULT '{}',
                    result_count INTEGER NOT NULL DEFAULT 0,
                    elapsed_ms INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'ok',
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (project_id, search_id)
                )""",
            """CREATE TABLE IF NOT EXISTS literature_notes (
                    project_id TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    note_id TEXT NOT NULL,
                    body TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL DEFAULT 'note',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (project_id, item_id, note_id)
                )""",
            "CREATE INDEX IF NOT EXISTS idx_search_history_project ON literature_search_history(project_id, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_literature_notes_item ON literature_notes(project_id, item_id, created_at)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_literature_notes_item",
            "DROP INDEX IF EXISTS idx_search_history_project",
            "DROP TABLE IF EXISTS literature_notes",
            "DROP TABLE IF EXISTS literature_search_history",
            "ALTER TABLE project_collection_items DROP COLUMN quality_score",
            "ALTER TABLE project_collection_items DROP COLUMN source_trust",
            "ALTER TABLE project_collection_items DROP COLUMN data_source",
            "ALTER TABLE project_collection_items DROP COLUMN literature_type",
            "ALTER TABLE project_collection_items DROP COLUMN citation_count",
            "ALTER TABLE project_collection_items DROP COLUMN keywords",
            "ALTER TABLE project_collection_items DROP COLUMN abstract",
        ],
    },
    26: {
        # RC14: Research-grade Evidence Graph extension. Purely additive - every statement is
        # either CREATE TABLE IF NOT EXISTS or an index, so an already-upgraded database is a
        # no-op and existing rows (RC1-RC13) are never touched.
        #
        # A Paper is a whole publication (a Source may be one paper, a chapter or a dataset, so
        # the Paper entity is the higher-order grouping that a Claim cites). ResearchQuestion is
        # the question a project investigates; each question links to the claims that answer it.
        # Finding is a research conclusion with its supporting claim and (optionally) a source;
        # Contradiction records two findings that conflict, kept for a human to adjudicate rather
        # than resolved by a majority vote. The aggregate verdict table records a single
        # multi-evidence verdict over a claim's whole evidence set, computed by the rule engine,
        # never self-declared by a model.
        "up": [
            """CREATE TABLE IF NOT EXISTS papers (
                   paper_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   title TEXT NOT NULL DEFAULT '',
                   authors TEXT NOT NULL DEFAULT '[]',
                   year INTEGER,
                   doi TEXT NOT NULL DEFAULT '',
                   venue TEXT NOT NULL DEFAULT '',
                   kind TEXT NOT NULL DEFAULT 'article',
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, paper_id)
               )""",
            """CREATE TABLE IF NOT EXISTS research_questions (
                   question_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   text TEXT NOT NULL,
                   kind TEXT NOT NULL DEFAULT 'question',
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, question_id)
               )""",
            """CREATE TABLE IF NOT EXISTS findings (
                   finding_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   claim_id TEXT NOT NULL DEFAULT '',
                   statement TEXT NOT NULL,
                   confidence REAL NOT NULL DEFAULT 0.0,
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, finding_id)
               )""",
            """CREATE TABLE IF NOT EXISTS contradictions (
                   contradiction_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   finding_a TEXT NOT NULL,
                   finding_b TEXT NOT NULL,
                   detail TEXT NOT NULL DEFAULT '',
                   status TEXT NOT NULL DEFAULT 'open',
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, contradiction_id)
               )""",
            """CREATE TABLE IF NOT EXISTS paper_claims (
                   project_id TEXT NOT NULL,
                   paper_id TEXT NOT NULL,
                   claim_id TEXT NOT NULL,
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, paper_id, claim_id)
               )""",
            """CREATE TABLE IF NOT EXISTS question_claims (
                   project_id TEXT NOT NULL,
                   question_id TEXT NOT NULL,
                   claim_id TEXT NOT NULL,
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, question_id, claim_id)
               )""",
            """CREATE TABLE IF NOT EXISTS aggregate_claim_verdicts (
                   verdict_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   claim_id TEXT NOT NULL,
                   result TEXT NOT NULL,
                   reason TEXT NOT NULL DEFAULT '',
                   evidence_ids TEXT NOT NULL DEFAULT '[]',
                   rule_version TEXT NOT NULL DEFAULT '',
                   model TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, verdict_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_papers_project ON papers(project_id)",
            "CREATE INDEX IF NOT EXISTS idx_papers_doi ON papers(project_id, doi)",
            "CREATE INDEX IF NOT EXISTS idx_questions_project ON research_questions(project_id)",
            "CREATE INDEX IF NOT EXISTS idx_findings_project ON findings(project_id)",
            "CREATE INDEX IF NOT EXISTS idx_findings_claim ON findings(project_id, claim_id)",
            "CREATE INDEX IF NOT EXISTS idx_contradictions_project ON contradictions(project_id)",
            "CREATE INDEX IF NOT EXISTS idx_paper_claims_claim ON paper_claims(project_id, claim_id)",
            "CREATE INDEX IF NOT EXISTS idx_question_claims_claim ON question_claims(project_id, claim_id)",
            "CREATE INDEX IF NOT EXISTS idx_agg_verdicts_claim ON aggregate_claim_verdicts(project_id, claim_id)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_agg_verdicts_claim",
            "DROP INDEX IF EXISTS idx_question_claims_claim",
            "DROP INDEX IF EXISTS idx_paper_claims_claim",
            "DROP INDEX IF EXISTS idx_contradictions_project",
            "DROP INDEX IF EXISTS idx_findings_claim",
            "DROP INDEX IF EXISTS idx_findings_project",
            "DROP INDEX IF EXISTS idx_questions_project",
            "DROP INDEX IF EXISTS idx_papers_doi",
            "DROP INDEX IF EXISTS idx_papers_project",
            "DROP TABLE IF EXISTS aggregate_claim_verdicts",
            "DROP TABLE IF EXISTS question_claims",
            "DROP TABLE IF EXISTS paper_claims",
            "DROP TABLE IF EXISTS contradictions",
            "DROP TABLE IF EXISTS findings",
            "DROP TABLE IF EXISTS research_questions",
            "DROP TABLE IF EXISTS papers",
        ],
    },
    27: {
        # RC15: Intelligent Study Design. Purely additive.
        "up": [
            """CREATE TABLE IF NOT EXISTS study_designs (
                   design_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   title TEXT NOT NULL DEFAULT \'\',
                   kind TEXT NOT NULL DEFAULT 'observational',
                   question_ids TEXT NOT NULL DEFAULT \'[]\',
                   variables TEXT NOT NULL DEFAULT \'{}\',
                   sample_size TEXT NOT NULL DEFAULT \'\',
                   inclusion_criteria TEXT NOT NULL DEFAULT \'[]\',
                   exclusion_criteria TEXT NOT NULL DEFAULT \'[]\',
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT \'\',
                   PRIMARY KEY (project_id, design_id)
               )""", """CREATE TABLE IF NOT EXISTS hypotheses (
                   hypothesis_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   design_id TEXT NOT NULL DEFAULT \'\',
                   statement TEXT NOT NULL,
                   direction TEXT NOT NULL DEFAULT 'positive',
                   type TEXT NOT NULL DEFAULT 'research_hypothesis',
                   status TEXT NOT NULL DEFAULT 'proposed',
                   confidence REAL NOT NULL DEFAULT 0.0,
                   supporting_evidence TEXT NOT NULL DEFAULT \'[]\',
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT \'\',
                   PRIMARY KEY (project_id, hypothesis_id)
               )""", """CREATE TABLE IF NOT EXISTS experiment_designs (
                   experiment_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   hypothesis_id TEXT NOT NULL DEFAULT \'\',
                   design_type TEXT NOT NULL DEFAULT 'none',
                   treatment_groups TEXT NOT NULL DEFAULT \'[]\',
                   control_group TEXT NOT NULL DEFAULT \'\',
                   outcome_measures TEXT NOT NULL DEFAULT \'[]\',
                   randomization TEXT NOT NULL DEFAULT \'\',
                   blinding TEXT NOT NULL DEFAULT \'\',
                   power TEXT NOT NULL DEFAULT \'\',
                   protocol TEXT NOT NULL DEFAULT \'\',
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT \'\',
                   PRIMARY KEY (project_id, experiment_id)
               )""", """CREATE TABLE IF NOT EXISTS research_gaps (
                   gap_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   domain TEXT NOT NULL DEFAULT \'\',
                   description TEXT NOT NULL,
                   evidence_covered TEXT NOT NULL DEFAULT \'[]\',
                   evidence_missing TEXT NOT NULL DEFAULT \'[]\',
                   severity TEXT NOT NULL DEFAULT 'medium',
                   status TEXT NOT NULL DEFAULT 'open',
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT \'\',
                   PRIMARY KEY (project_id, gap_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_study_designs_project ON study_designs(project_id)",
            "CREATE INDEX IF NOT EXISTS idx_hypotheses_project ON hypotheses(project_id)",
            "CREATE INDEX IF NOT EXISTS idx_hypotheses_design ON hypotheses(project_id, design_id)",
            "CREATE INDEX IF NOT EXISTS idx_experiment_project ON experiment_designs(project_id)",
            "CREATE INDEX IF NOT EXISTS idx_experiment_hypothesis ON experiment_designs(project_id, hypothesis_id)",
            "CREATE INDEX IF NOT EXISTS idx_research_gaps_project ON research_gaps(project_id)",
            "CREATE INDEX IF NOT EXISTS idx_research_gaps_severity ON research_gaps(project_id, severity)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_research_gaps_severity",
            "DROP INDEX IF EXISTS idx_research_gaps_project",
            "DROP INDEX IF EXISTS idx_experiment_hypothesis",
            "DROP INDEX IF EXISTS idx_experiment_project",
            "DROP INDEX IF EXISTS idx_hypotheses_design",
            "DROP INDEX IF EXISTS idx_hypotheses_project",
            "DROP INDEX IF EXISTS idx_study_designs_project",
            "DROP TABLE IF EXISTS research_gaps",
            "DROP TABLE IF EXISTS experiment_designs",
            "DROP TABLE IF EXISTS hypotheses",
            "DROP TABLE IF EXISTS study_designs",
        ],
    },
    28: {
        # RC16: Data Analysis & Experiment Engine. Purely additive - analysis datasets, runs
        # and artifacts. Every statement is CREATE TABLE IF NOT EXISTS, so re-running against an
        # upgraded database is a no-op and RC1-RC15 data is untouched.
        "up": [
            """CREATE TABLE IF NOT EXISTS analysis_datasets (
                   dataset_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   name TEXT NOT NULL DEFAULT '',
                   kind TEXT NOT NULL DEFAULT 'csv',
                   path TEXT NOT NULL DEFAULT '',
                   sha256 TEXT NOT NULL DEFAULT '',
                   rows_count INTEGER NOT NULL DEFAULT 0,
                   columns_json TEXT NOT NULL DEFAULT '[]',
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, dataset_id)
               )""",
            """CREATE TABLE IF NOT EXISTS analysis_runs (
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   dataset_id TEXT NOT NULL DEFAULT '',
                   code TEXT NOT NULL DEFAULT '',
                   code_sha256 TEXT NOT NULL DEFAULT '',
                   status TEXT NOT NULL DEFAULT 'pending',
                   result_json TEXT NOT NULL DEFAULT '{}',
                   stdout TEXT NOT NULL DEFAULT '',
                   stderr TEXT NOT NULL DEFAULT '',
                   elapsed_ms INTEGER NOT NULL DEFAULT 0,
                   reproducibility_key TEXT NOT NULL DEFAULT '',
                   runner_version TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, run_id)
               )""",
            """CREATE TABLE IF NOT EXISTS analysis_artifacts (
                   artifact_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   run_id TEXT NOT NULL,
                   kind TEXT NOT NULL DEFAULT 'file',
                   path TEXT NOT NULL DEFAULT '',
                   sha256 TEXT NOT NULL DEFAULT '',
                   size_bytes INTEGER NOT NULL DEFAULT 0,
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, artifact_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_analysis_datasets_project ON analysis_datasets(project_id)",
            "CREATE INDEX IF NOT EXISTS idx_analysis_runs_project ON analysis_runs(project_id)",
            "CREATE INDEX IF NOT EXISTS idx_analysis_runs_dataset ON analysis_runs(project_id, dataset_id)",
            "CREATE INDEX IF NOT EXISTS idx_analysis_artifacts_run ON analysis_artifacts(project_id, run_id)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_analysis_artifacts_run",
            "DROP INDEX IF EXISTS idx_analysis_runs_dataset",
            "DROP INDEX IF EXISTS idx_analysis_runs_project",
            "DROP INDEX IF EXISTS idx_analysis_datasets_project",
            "DROP TABLE IF EXISTS analysis_artifacts",
            "DROP TABLE IF EXISTS analysis_runs",
            "DROP TABLE IF EXISTS analysis_datasets",
        ],
    },
    29: {
        # RC17: Thesis Writing Engine. Purely additive - two append-only tables, no existing
        # table, column or row is touched.
        #
        # ``thesis_chapter_versions`` keeps every saved chapter body as an immutable version so
        # a rewrite never destroys the previous text; restoring an old version appends a new
        # row instead of deleting history. ``thesis_writing_runs`` records each real model
        # generation (outline / draft / rewrite / expand / polish) with its model, provider,
        # token usage, elapsed time and the sha256 of the produced text, so the writing history
        # is auditable rather than only visible in the audit log.
        "up": [
            """CREATE TABLE IF NOT EXISTS thesis_chapter_versions (
                   version_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   chapter_id TEXT NOT NULL,
                   version INTEGER NOT NULL DEFAULT 0,
                   title TEXT NOT NULL DEFAULT '',
                   body TEXT NOT NULL DEFAULT '',
                   body_sha256 TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, version_id)
               )""",
            """CREATE TABLE IF NOT EXISTS thesis_writing_runs (
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   chapter_id TEXT NOT NULL DEFAULT '',
                   kind TEXT NOT NULL DEFAULT 'chapter',
                   mode TEXT NOT NULL DEFAULT '',
                   model TEXT NOT NULL DEFAULT '',
                   provider TEXT NOT NULL DEFAULT '',
                   prompt_tokens INTEGER NOT NULL DEFAULT 0,
                   completion_tokens INTEGER NOT NULL DEFAULT 0,
                   total_tokens INTEGER NOT NULL DEFAULT 0,
                   elapsed_ms INTEGER NOT NULL DEFAULT 0,
                   saved INTEGER NOT NULL DEFAULT 0,
                   output_sha256 TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, run_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_thesis_chapter_versions_chapter"
            " ON thesis_chapter_versions(project_id, chapter_id)",
            "CREATE INDEX IF NOT EXISTS idx_thesis_writing_runs_project"
            " ON thesis_writing_runs(project_id, created_at)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_thesis_writing_runs_project",
            "DROP INDEX IF EXISTS idx_thesis_chapter_versions_chapter",
            "DROP TABLE IF EXISTS thesis_writing_runs",
            "DROP TABLE IF EXISTS thesis_chapter_versions",
        ],
    },
    30: {
        # RC18: Thesis Quality Gate. Purely additive - one append-only table. Each row is one
        # gate run over the thesis draft: the verdict, the reasons, the citation summary, the
        # claim summary and (when available) the linked RC6.6 quality run. Runs are never
        # updated or deleted, so a later pass does not erase an earlier failure.
        "up": [
            """CREATE TABLE IF NOT EXISTS quality_gate_runs (
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   paper_ref TEXT NOT NULL DEFAULT '',
                   verdict TEXT NOT NULL DEFAULT 'BLOCKED',
                   reasons_json TEXT NOT NULL DEFAULT '[]',
                   citation_summary_json TEXT NOT NULL DEFAULT '{}',
                   claim_summary_json TEXT NOT NULL DEFAULT '{}',
                   quality_run_id TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   created_by TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, run_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_quality_gate_runs_project"
            " ON quality_gate_runs(project_id, created_at)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_quality_gate_runs_project",
            "DROP TABLE IF EXISTS quality_gate_runs",
        ],
    },
    31: {
        # RC19: Multi-Agent Collaboration. Two additive tables record one collaboration
        # run and the per-agent tasks it dispatched. Runs and tasks are append-only:
        # a retry updates the task row, never deletes history, and a failed reviewer
        # stays visible instead of being silently dropped.
        "up": [
            """CREATE TABLE IF NOT EXISTS collab_runs (
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   paper_ref TEXT NOT NULL DEFAULT '',
                   state TEXT NOT NULL DEFAULT 'running',
                   reviewer_count INTEGER NOT NULL DEFAULT 0,
                   task_count INTEGER NOT NULL DEFAULT 0,
                   failed_tasks INTEGER NOT NULL DEFAULT 0,
                   total_tokens INTEGER NOT NULL DEFAULT 0,
                   estimated_cost_usd REAL NOT NULL DEFAULT 0,
                   execution_mode TEXT NOT NULL DEFAULT 'deterministic',
                   review_run_id TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL,
                   finished_at TEXT NOT NULL DEFAULT '',
                   created_by TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, run_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_collab_runs_project"
            " ON collab_runs(project_id, created_at)",
            """CREATE TABLE IF NOT EXISTS collab_tasks (
                   task_id TEXT NOT NULL,
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   agent_id TEXT NOT NULL DEFAULT '',
                   role TEXT NOT NULL DEFAULT '',
                   state TEXT NOT NULL DEFAULT 'pending',
                   attempts INTEGER NOT NULL DEFAULT 0,
                   elapsed_ms INTEGER NOT NULL DEFAULT 0,
                   prompt_tokens INTEGER NOT NULL DEFAULT 0,
                   completion_tokens INTEGER NOT NULL DEFAULT 0,
                   total_tokens INTEGER NOT NULL DEFAULT 0,
                   finding_count INTEGER NOT NULL DEFAULT 0,
                   error TEXT NOT NULL DEFAULT '',
                   started_at TEXT NOT NULL DEFAULT '',
                   finished_at TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, task_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_collab_tasks_run"
            " ON collab_tasks(project_id, run_id, started_at)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_collab_tasks_run",
            "DROP TABLE IF EXISTS collab_tasks",
            "DROP INDEX IF EXISTS idx_collab_runs_project",
            "DROP TABLE IF EXISTS collab_runs",
        ],
    },
    32: {
        # RC20: End-to-end research loop. One run records the ordered steps from
        # literature retrieval to delivery; each step keeps its own state and the
        # real evidence it produced (counts, gate verdict, review run, export path).
        # Steps are never fabricated: a missing input becomes ``blocked`` with a
        # reason instead of a synthetic success.
        "up": [
            """CREATE TABLE IF NOT EXISTS research_loop_runs (
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   topic TEXT NOT NULL DEFAULT '',
                   paper_ref TEXT NOT NULL DEFAULT '',
                   state TEXT NOT NULL DEFAULT 'running',
                   step_count INTEGER NOT NULL DEFAULT 0,
                   completed_steps INTEGER NOT NULL DEFAULT 0,
                   blocked_steps INTEGER NOT NULL DEFAULT 0,
                   failed_steps INTEGER NOT NULL DEFAULT 0,
                   options_json TEXT NOT NULL DEFAULT '{}',
                   created_at TEXT NOT NULL,
                   finished_at TEXT NOT NULL DEFAULT '',
                   created_by TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, run_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_research_loop_runs_project"
            " ON research_loop_runs(project_id, created_at)",
            """CREATE TABLE IF NOT EXISTS research_loop_steps (
                   step_id TEXT NOT NULL,
                   run_id TEXT NOT NULL,
                   project_id TEXT NOT NULL,
                   name TEXT NOT NULL,
                   ordinal INTEGER NOT NULL DEFAULT 0,
                   state TEXT NOT NULL DEFAULT 'pending',
                   detail_json TEXT NOT NULL DEFAULT '{}',
                   error TEXT NOT NULL DEFAULT '',
                   started_at TEXT NOT NULL DEFAULT '',
                   finished_at TEXT NOT NULL DEFAULT '',
                   PRIMARY KEY (project_id, step_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_research_loop_steps_run"
            " ON research_loop_steps(project_id, run_id, ordinal)",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_research_loop_steps_run",
            "DROP TABLE IF EXISTS research_loop_steps",
            "DROP INDEX IF EXISTS idx_research_loop_runs_project",
            "DROP TABLE IF EXISTS research_loop_runs",
        ],
    },
    33: {
        # RC21.3: project-level RBAC. Identity is a local principal (desktop launch
        # user or an explicit X-RF-User); permissions are project-scoped roles with a
        # strict hierarchy. Existing projects are backfilled to the local owner so
        # the upgrade never locks a user out of their own data.
        "up": [
            """CREATE TABLE IF NOT EXISTS users (
                   user_id TEXT PRIMARY KEY,
                   display_name TEXT NOT NULL DEFAULT '',
                   role TEXT NOT NULL DEFAULT 'member',
                   created_at TEXT NOT NULL
               )""",
            """CREATE TABLE IF NOT EXISTS project_members (
                   project_id TEXT NOT NULL,
                   user_id TEXT NOT NULL,
                   role TEXT NOT NULL DEFAULT 'viewer',
                   created_at TEXT NOT NULL,
                   PRIMARY KEY (project_id, user_id)
               )""",
            "CREATE INDEX IF NOT EXISTS idx_project_members_user"
            " ON project_members(user_id, project_id)",
            """CREATE TABLE IF NOT EXISTS permission_audit (
                   audit_id TEXT PRIMARY KEY,
                   user_id TEXT NOT NULL DEFAULT '',
                   project_id TEXT NOT NULL DEFAULT '',
                   action TEXT NOT NULL DEFAULT '',
                   allowed INTEGER NOT NULL DEFAULT 0,
                   reason TEXT NOT NULL DEFAULT '',
                   created_at TEXT NOT NULL
               )""",
            "CREATE INDEX IF NOT EXISTS idx_permission_audit_project"
            " ON permission_audit(project_id, created_at)",
            "INSERT OR IGNORE INTO users (user_id, display_name, role, created_at)"
            " VALUES ('local-owner', 'Local Owner', 'admin',"
            " strftime('%Y-%m-%dT%H:%M:%SZ','now'))",
            "INSERT OR IGNORE INTO project_members (project_id, user_id, role, created_at)"
            " SELECT project_id, 'local-owner', 'owner',"
            " strftime('%Y-%m-%dT%H:%M:%SZ','now') FROM projects",
            "INSERT OR IGNORE INTO project_members (project_id, user_id, role, created_at)"
            " SELECT project_id, 'local-owner', 'owner',"
            " strftime('%Y-%m-%dT%H:%M:%SZ','now') FROM thesis_projects",
        ],
        "down": [
            "DROP INDEX IF EXISTS idx_permission_audit_project",
            "DROP TABLE IF EXISTS permission_audit",
            "DROP INDEX IF EXISTS idx_project_members_user",
            "DROP TABLE IF EXISTS project_members",
            "DROP TABLE IF EXISTS users",
        ],
    },
}



class StoreError(RuntimeError):
    """Raised for store-level misuse that the caller must surface."""


class Store:
    def __init__(self, directory: Path | str, name: str = "rf.db") -> None:
        given = Path(directory)
        # Callers may pass either a state directory or the .db file itself.
        if given.suffix.lower() == ".db":
            self.path = given
            self.dir = given.parent
        else:
            self.dir = given
            self.path = self.dir / name
        self.dir.mkdir(parents=True, exist_ok=True)
        # A store that existed before this process opened it must still be readable.
        # Creating a fresh schema over a truncated file would look like "the user has
        # no history" when the truth is "the history is damaged".
        if self.path.is_file() and self.path.stat().st_size > 0:
            self._verify_existing_file()
        # One connection per thread: the runner writes events while HTTP handler
        # threads read them, and a shared connection is not safe for that.
        self._local = threading.local()
        self._connections: list[sqlite3.Connection] = []
        self._lock = threading.Lock()
        # Lease credentials known to *this* store object. The durable engine
        # records them when it claims a task so same-process telemetry writers
        # (runtime adapters) can authenticate without threading a token through
        # every callback. A different process/store has no entry here and is
        # therefore fenced out.
        self._lease_credentials: dict[str, tuple[str, int]] = {}
        self._lease_lock = threading.Lock()
        conn = self._connect()
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        conn.commit()
        self.migrate()
        # Fold any pre-existing EvidenceLedger rows into the v12 graph. Safe to repeat on
        # every startup: backfill_legacy_evidence only touches rows still marked unmapped, so a
        # database already upgraded (or upgraded between schema apply and here) is a no-op and
        # no legacy record is ever silently dropped.
        if self.schema_version >= 12:
            self._backfill_evidence_graph()

    def _verify_existing_file(self) -> None:
        """Refuse to serve a database that is present but unreadable.

        A damaged file fails ``PRAGMA quick_check`` (or cannot be opened at all); either
        way the sidecar must fail loudly instead of presenting an empty history.
        """

        last: Exception | None = None
        row = None
        for _attempt in range(8):
            try:
                probe = sqlite3.connect(str(self.path), check_same_thread=False, timeout=5)
                try:
                    row = probe.execute("PRAGMA quick_check").fetchone()
                finally:
                    probe.close()
                break
            except sqlite3.Error as error:  # a killed writer can hold the file briefly
                last = error
                time.sleep(0.25)
        else:  # pragma: no cover - only when the file stays locked forever
            raise StoreError(f"the store at {self.path} cannot be opened: {last}")
        verdict = str(row[0]) if row else "unknown"
        if verdict.lower() != "ok":
            raise StoreError(
                f"the store at {self.path} is damaged ({verdict}); refusing to start over it - "
                "restore a backup or move the file aside"
            )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        with self._lock:
            self._connections.append(conn)
        return conn

    @property
    def conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = self._connect()
            self._local.conn = conn
        return conn

    # ------------------------------------------------------------ migrations
    @property
    def schema_version(self) -> int:
        row = self.conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
        return int(row["v"] or 0)

    def migrate(self, to: int | None = None) -> int:
        """Apply or roll back migrations until the schema is at ``to`` (default latest)."""
        target = SCHEMA_VERSION if to is None else to
        current = self.schema_version
        if current > SCHEMA_VERSION:
            raise StoreError(f"schema {current} is newer than this build ({SCHEMA_VERSION})")
        if target > SCHEMA_VERSION:
            raise StoreError(f"schema {target} is newer than this build ({SCHEMA_VERSION})")
        while current < target:
            step = current + 1
            with self.conn:  # one transaction per version: never half-applied
                # Python's sqlite3 driver autocommits DDL unless a transaction is opened
                # explicitly; without this a failure part-way through a version would leave
                # a half-applied table behind instead of rolling the whole version back.
                self.conn.execute("BEGIN")
                for stmt in MIGRATIONS[step]["up"]:
                    self.conn.execute(stmt)
                # v23 is the RC11.4 durable task engine. The SQL list creates the
                # P3 tables and arms the immutability triggers; the task/event
                # hash columns and the event-chain backfill are guarded Python
                # steps that must run inside the same transaction.
                if step == 23:
                    self._apply_v23_durable_schema(p3_preexisting=False)
                self.conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (step, _now()),
                )
            current = step
            # v12 is the evidence graph. After its tables exist, fold any pre-existing
            # EvidenceLedger data (JSON in thesis_documents) into the graph so nothing is
            # silently dropped. The backfill is idempotent and never fabricates a
            # verification: imported rows are marked as legacy and left unverified.
            if step == 12:
                self._backfill_evidence_graph()
        while current > target:
            step = current
            with self.conn:
                self.conn.execute("BEGIN")
                for stmt in MIGRATIONS[step]["down"]:
                    self.conn.execute(stmt)
                if step == 23:
                    self._drop_v23_schema()
                self.conn.execute("DELETE FROM schema_migrations WHERE version = ?", (step,))
            current = step - 1
        return current

    def _backfill_evidence_graph(self) -> dict[str, int]:
        """Fold pre-RC6.1 EvidenceLedger rows into the evidence graph tables (see v12).

        Deliberately deferred into a lazy import: ``runtime.thesis`` is optional for a store
        that has no thesis workspace, and the migration must never fail just because the thesis
        layer is unavailable. A store with no ``thesis_documents`` rows simply backfills nothing.
        """

        try:
            from runtime.thesis.evidence_graph import backfill_legacy_evidence
        except Exception:  # noqa: BLE001 - thesis layer missing: schema is still valid
            return {"claims": 0, "sources": 0, "evidence": 0, "locators": 0, "edges": 0, "unmapped": 0}
        return backfill_legacy_evidence(self)

    # ------------------------------------------------------- v23 durable schema

    #: RC11.4 durable task-engine columns on ``tasks``.
    _DURABLE_TASK_COLUMNS: dict[str, str] = {
        "durable_state": "ALTER TABLE tasks ADD COLUMN durable_state TEXT",
        "checkpoint_id": "ALTER TABLE tasks ADD COLUMN checkpoint_id TEXT",
        "attempt_count": "ALTER TABLE tasks ADD COLUMN attempt_count INTEGER NOT NULL DEFAULT 0",
        "lease_owner": "ALTER TABLE tasks ADD COLUMN lease_owner TEXT",
        "lease_expires_at": "ALTER TABLE tasks ADD COLUMN lease_expires_at TEXT",
        "next_retry_at": "ALTER TABLE tasks ADD COLUMN next_retry_at TEXT",
        "idempotency_key": "ALTER TABLE tasks ADD COLUMN idempotency_key TEXT",
        "fencing_token": "ALTER TABLE tasks ADD COLUMN fencing_token INTEGER NOT NULL DEFAULT 0",
    }

    _HARDENING_COLUMNS: dict[str, dict[str, str]] = {
        "events": {
            "event_id": "ALTER TABLE events ADD COLUMN event_id TEXT",
            "prev_hash": "ALTER TABLE events ADD COLUMN prev_hash TEXT",
            "content_hash": "ALTER TABLE events ADD COLUMN content_hash TEXT",
        },
        "tool_invocations": {
            "idempotent": "ALTER TABLE tool_invocations ADD COLUMN idempotent INTEGER NOT NULL DEFAULT 1",
        },
        "task_checkpoints": {
            "event_id": "ALTER TABLE task_checkpoints ADD COLUMN event_id TEXT",
            "event_hash": "ALTER TABLE task_checkpoints ADD COLUMN event_hash TEXT",
        },
    }

    def _table_exists(self, name: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
        ).fetchone()
        return row is not None

    def _table_columns(self, table: str) -> set[str]:
        return {
            str(row["name"]) for row in self.conn.execute(f"PRAGMA table_info({table})")
        }

    def _task_columns(self) -> set[str]:
        return self._table_columns("tasks")

    def _ensure_columns(self, table: str, mapping: dict[str, str]) -> list[str]:
        present = self._table_columns(table)
        added: list[str] = []
        for name, statement in mapping.items():
            if name in present:
                continue
            self.conn.execute(statement)
            added.append(name)
        return added

    def _ensure_durable_columns(self) -> list[str]:
        """Add the durable task columns that are missing. Idempotent by construction."""
        return self._ensure_columns("tasks", self._DURABLE_TASK_COLUMNS)

    def _drop_durable_columns(self) -> list[str]:
        """Drop the durable task columns on rollback (best-effort on old SQLite)."""
        present = self._task_columns()
        dropped: list[str] = []
        for name in reversed(list(self._DURABLE_TASK_COLUMNS)):
            if name not in present:
                continue
            try:
                self.conn.execute(f"ALTER TABLE tasks DROP COLUMN {name}")
                dropped.append(name)
            except sqlite3.OperationalError:
                # Older SQLite (<3.35) cannot drop a column. The columns are inert
                # once the durable tables are gone, so this is reported, not fatal.
                pass
        return dropped

    def _apply_v23_durable_schema(self, *, p3_preexisting: bool) -> dict[str, Any]:
        """Add v23 columns, backfill the event hash chain and arm the guards.

        Called inside the migration transaction. Every step is idempotent so the
        same helper can be used by an explicit repair command or a test.
        """
        added: dict[str, list[str]] = {}
        added["tasks"] = self._ensure_durable_columns()
        for table, mapping in self._HARDENING_COLUMNS.items():
            if self._table_exists(table):
                added[table] = self._ensure_columns(table, mapping)
        backfilled = self._backfill_event_chain()
        self.conn.execute(
            "INSERT OR REPLACE INTO schema_migration_meta (key, value) VALUES (?, ?)",
            ("v23.p3_preexisting", "1" if p3_preexisting else "0"),
        )
        self.conn.execute("DROP INDEX IF EXISTS idx_events_task_seq")
        self.conn.execute("CREATE UNIQUE INDEX idx_events_task_seq ON events(task_id, seq)")
        self.conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_events_event_id "
            "ON events(event_id) WHERE event_id IS NOT NULL"
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_tool_invocations_lookup "
            "ON tool_invocations(task_id, tool_name, args_hash)"
        )
        # Event-log immutability is a database property, not a convention.
        # Created *after* the hash-chain backfill so the backfill's own updates
        # of legacy rows are not rejected by the very trigger they arm.
        self.conn.execute(
            "CREATE TRIGGER IF NOT EXISTS events_no_update "
            "BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'EVENT_IMMUTABLE'); END"
        )
        self.conn.execute(
            "CREATE TRIGGER IF NOT EXISTS events_no_delete "
            "BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'EVENT_IMMUTABLE'); END"
        )
        # Resolved tool/effect records may not be destroyed or reclassified.
        self.conn.execute(
            "CREATE TRIGGER IF NOT EXISTS tool_invocations_no_delete "
            "BEFORE DELETE ON tool_invocations BEGIN SELECT RAISE(ABORT, 'TOOL_INVOCATION_IMMUTABLE'); END"
        )
        self.conn.execute(
            "CREATE TRIGGER IF NOT EXISTS external_effects_no_delete "
            "BEFORE DELETE ON external_effects BEGIN SELECT RAISE(ABORT, 'EFFECT_IMMUTABLE'); END"
        )
        self.conn.execute(
            "CREATE TRIGGER IF NOT EXISTS tool_invocations_no_reclassify "
            "BEFORE UPDATE OF status ON tool_invocations "
            "WHEN OLD.status IN ('succeeded', 'failed') AND NEW.status <> OLD.status "
            "BEGIN SELECT RAISE(ABORT, 'TOOL_INVOCATION_IMMUTABLE'); END"
        )
        self.conn.execute(
            "CREATE TRIGGER IF NOT EXISTS external_effects_no_reclassify "
            "BEFORE UPDATE OF status ON external_effects "
            "WHEN OLD.status IN ('committed', 'failed') AND NEW.status <> OLD.status "
            "BEGIN SELECT RAISE(ABORT, 'EFFECT_IMMUTABLE'); END"
        )
        return {"added": added, "backfilled_events": backfilled}

    def _backfill_event_chain(self) -> int:
        """Fill missing hash-chain fields for every existing event.

        Existing rows are only updated when a field is missing or the digest no
        longer matches. A database that already has duplicate ``(task_id, seq)``
        rows cannot be chained unambiguously; migration fails loudly rather than
        choosing one row and silently discarding the other.
        """
        duplicate = self.conn.execute(
            "SELECT task_id, seq, COUNT(*) AS n FROM events "
            "GROUP BY task_id, seq HAVING n > 1 LIMIT 1"
        ).fetchone()
        if duplicate is not None:
            raise StoreError(
                "EVENT_SEQ_DUPLICATE: cannot harden the event log because task "
                f"{duplicate['task_id']!r} has {duplicate['n']} rows at seq {duplicate['seq']}"
            )
        rows = self.conn.execute(
            "SELECT rowid AS rid, task_id, run_id, seq, at, type, payload, raw_event_type, "
            "event_id, prev_hash, content_hash FROM events ORDER BY task_id, seq, rowid"
        ).fetchall()
        current_task = ""
        prev_hash = ""
        changed = 0
        head: dict[str, tuple[int, str, str]] = {}
        for row in rows:
            task_id = str(row["task_id"])
            if task_id != current_task:
                current_task = task_id
                prev_hash = ""
            seq = int(row["seq"])
            event_id = str(row["event_id"] or "") or uuid.uuid5(
                uuid.NAMESPACE_URL, f"researchforge:event:{task_id}:{seq}"
            ).hex
            payload_json = self._canonical_payload_json(row["payload"])
            content_hash = self.event_content_hash(
                event_id=event_id,
                task_id=task_id,
                run_id=str(row["run_id"] or ""),
                seq=seq,
                at=str(row["at"] or ""),
                event_type=str(row["type"] or ""),
                payload_json=payload_json,
                raw_event_type=row["raw_event_type"],
                prev_hash=prev_hash,
            )
            if (
                str(row["event_id"] or "") != event_id
                or str(row["prev_hash"] or "") != prev_hash
                or str(row["content_hash"] or "") != content_hash
            ):
                self.conn.execute(
                    "UPDATE events SET event_id = ?, prev_hash = ?, content_hash = ? "
                    "WHERE rowid = ?",
                    (event_id, prev_hash, content_hash, int(row["rid"])),
                )
                changed += 1
            prev_hash = content_hash
            head[task_id] = (seq, event_id, content_hash)
        for task_id, (seq, event_id, content_hash) in head.items():
            self.conn.execute(
                "INSERT OR REPLACE INTO event_heads "
                "(task_id, seq, event_id, content_hash, updated_at) VALUES (?, ?, ?, ?, ?)",
                (task_id, seq, event_id, content_hash, _now()),
            )
        return changed

    def _drop_v23_schema(self) -> dict[str, Any]:
        """Undo v23 hardening without destroying a pre-existing v22 baseline."""
        row = None
        if self._table_exists("schema_migration_meta"):
            row = self.conn.execute(
                "SELECT value FROM schema_migration_meta WHERE key = 'v23.p3_preexisting'"
            ).fetchone()
        p3_preexisting = True if row is None else str(row["value"]) == "1"
        dropped: list[str] = []
        for index in ("idx_events_event_id", "idx_tool_invocations_lookup"):
            self.conn.execute(f"DROP INDEX IF EXISTS {index}")
        self.conn.execute("DROP INDEX IF EXISTS idx_events_task_seq")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_events_task_seq ON events(task_id, seq)")
        for table, mapping in self._HARDENING_COLUMNS.items():
            present = self._table_columns(table) if self._table_exists(table) else set()
            for name in reversed(list(mapping)):
                if name not in present:
                    continue
                try:
                    self.conn.execute(f"ALTER TABLE {table} DROP COLUMN {name}")
                    dropped.append(f"{table}.{name}")
                except sqlite3.OperationalError:
                    pass
        if not p3_preexisting:
            dropped.extend(self._drop_durable_columns())
            for index in (
                "idx_external_effects_task",
                "idx_tool_invocations_task",
                "idx_task_checkpoints_task",
            ):
                self.conn.execute(f"DROP INDEX IF EXISTS {index}")
            self.conn.execute("DROP TABLE IF EXISTS external_effects")
            self.conn.execute("DROP TABLE IF EXISTS tool_invocations")
            self.conn.execute("DROP TABLE IF EXISTS task_idempotency")
            self.conn.execute("DROP TABLE IF EXISTS task_checkpoints")
        self.conn.execute("DROP TABLE IF EXISTS event_heads")
        self.conn.execute("DROP TABLE IF EXISTS schema_migration_meta")
        return {"p3_preexisting": p3_preexisting, "dropped_columns": dropped}

    def backup(self, destination: Path | str) -> str:
        """Consistent copy of the database (safe while the app is running)."""
        dest_path = Path(destination)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        if dest_path.exists():
            dest_path.unlink()
        target = sqlite3.connect(str(dest_path))
        try:
            self.conn.backup(target)
        finally:
            target.close()
        return str(dest_path)

    def restore_from(self, backup_path: Path | str, *, keep_previous: bool = True) -> dict[str, Any]:
        """Replace the live database with a verified SQLite backup file.

        This is the recovery half of backup/restore. It is deliberately atomic and keeps the
        current database aside so a bad restore can be undone: the previous ``.db`` is moved to
        ``<db>.pre-restore-<stamp>`` and the WAL/SHM sidecars are removed before the backup is
        copied in. Connections are closed first so the running store reopens the new file.

        Callers must verify the backup (integrity + schema compatibility) before invoking this;
        this method does the physical swap only.
        """
        source = Path(backup_path)
        if not source.is_file():
            raise StoreError(f"backup file not found: {source}")
        with self._lock:
            connections = list(self._connections)
            self._connections.clear()
        for conn in connections:
            try:
                conn.commit()
                conn.close()
            except sqlite3.Error:
                continue
        self._local = threading.local()

        stamp = time.strftime("%Y%m%dT%H%M%S")
        previous = None
        if keep_previous and self.path.is_file():
            previous = self.path.with_name(f"{self.path.name}.pre-restore-{stamp}")
            self.path.replace(previous)
        import shutil as _shutil

        _shutil.copyfile(str(source), str(self.path))
        for suffix in ("-wal", "-shm"):
            side = Path(str(self.path) + suffix)
            if side.exists():
                side.unlink()
        # Reopening runs migrations over the restored file, so the store is usable immediately.
        conn = self._connect()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.commit()
        return {
            "restored_from": str(source),
            "database_path": str(self.path),
            "previous_database": str(previous) if previous else "",
            "schema_version": self.schema_version,
        }

    def integrity(self) -> list[str]:
        rows = self.conn.execute("PRAGMA integrity_check").fetchall()
        return [str(r[0]) for r in rows]

    def table_names(self) -> list[str]:
        """User tables in the live schema, ordered by name (excludes sqlite internals)."""
        rows = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        return [str(r["name"]) for r in rows]

    def row_count(self) -> int:
        """Total rows across every user table - a coarse but real durability indicator."""
        total = 0
        for name in self.table_names():
            total += int(self.conn.execute(f'SELECT COUNT(*) AS c FROM "{name}"').fetchone()["c"])
        return total

    def backup_run_id(self) -> str:
        return f"bk_{uuid.uuid4().hex[:12]}"

    def record_backup_run(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Append one backup-run record. Never overwrites: one row per backup attempt."""
        run_id = str(entry.get("run_id") or self.backup_run_id())
        with self.conn:
            self.conn.execute(
                "INSERT INTO backup_runs"
                " (run_id, created_at, database_path, file_path, byte_size, table_count,"
                "  row_count, integrity, sha256, schema_version, status, note)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    str(entry.get("created_at") or _now()),
                    str(entry.get("database_path") or ""),
                    str(entry.get("file_path") or ""),
                    int(entry.get("byte_size") or 0),
                    int(entry.get("table_count") or 0),
                    int(entry.get("row_count") or 0),
                    str(entry.get("integrity") or ""),
                    str(entry.get("sha256") or ""),
                    int(entry.get("schema_version") or self.schema_version),
                    str(entry.get("status") or "ok"),
                    str(entry.get("note") or ""),
                ),
            )
        return self.get_backup_run(run_id)

    def get_backup_run(self, run_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM backup_runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            raise StoreError(f"unknown backup run {run_id}")
        return dict(row)

    def list_backup_runs(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM backup_runs ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (max(1, int(limit)),),
        ).fetchall()
        return [dict(r) for r in rows]

    def llm_call_stats(self) -> dict[str, Any]:
        """Aggregate the real model-call log. Sums are over the rows that actually exist."""
        row = self.conn.execute(
            "SELECT COUNT(*) AS total,"
            " SUM(CASE WHEN status = 'ok' THEN 1 ELSE 0 END) AS ok,"
            " SUM(CASE WHEN status != 'ok' THEN 1 ELSE 0 END) AS errors,"
            " COALESCE(SUM(input_tokens), 0) AS input_tokens,"
            " COALESCE(SUM(output_tokens), 0) AS output_tokens,"
            " COALESCE(SUM(cached_tokens), 0) AS cached_tokens,"
            " COALESCE(SUM(retry_count), 0) AS retries,"
            " MIN(created_at) AS first_at,"
            " MAX(created_at) AS last_at"
            " FROM llm_call_log"
        ).fetchone()
        return {
            "total": int(row["total"] or 0),
            "ok": int(row["ok"] or 0),
            "errors": int(row["errors"] or 0),
            "input_tokens": int(row["input_tokens"] or 0),
            "output_tokens": int(row["output_tokens"] or 0),
            "cached_tokens": int(row["cached_tokens"] or 0),
            "retries": int(row["retries"] or 0),
            "first_at": row["first_at"] or "",
            "last_at": row["last_at"] or "",
        }

    # --------------------------------------------------------------- history
    def history(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT run_id, title, opened_at, open_count, records, state "
            "FROM run_history ORDER BY opened_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            {
                "runId": row["run_id"],
                "title": row["title"],
                "openedAt": row["opened_at"],
                "openCount": row["open_count"],
                "records": row["records"],
                "state": row["state"],
            }
            for row in rows
        ]

    def record_open(self, run_id: str, title: str, records: int, state: str) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                """INSERT INTO run_history (run_id, title, opened_at, open_count, records, state)
                   VALUES (?, ?, ?, 1, ?, ?)
                   ON CONFLICT(run_id) DO UPDATE SET
                     opened_at = excluded.opened_at,
                     open_count = run_history.open_count + 1,
                     records = excluded.records,
                     state = excluded.state""",
                (run_id, title, _now(), int(records), state),
            )
        return {"run_id": run_id, "title": title, "records": records, "state": state}

    def clear_history(self) -> int:
        with self.conn:
            cur = self.conn.execute("DELETE FROM run_history")
        return cur.rowcount

    # ----------------------------------------------------------------- audit
    def audit(self, action: str, detail: Any = None) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO audit (at, action, detail) VALUES (?, ?, ?)",
                (_now(), action, json.dumps(detail or {}, ensure_ascii=False)),
            )

    def audit_tail(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id, at, action, detail FROM audit ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        out = []
        for row in reversed(rows):
            item = dict(row)
            try:
                item["detail"] = json.loads(item["detail"])
            except json.JSONDecodeError:
                pass
            out.append(item)
        return out

    # -------------------------------------------------------------- projects
    #: RC9 project lifecycle states. ``archived`` is a separate flag kept from RC1; the
    #: status column carries the RC9 lifecycle and is validated by the service layer.
    PROJECT_STATUSES = frozenset({"active", "paused", "completed", "archived"})

    _PROJECT_COLS = (
        "project_id, name, root, archived, topic, description, discipline, status,"
        " completed_at, created_at, updated_at, research_questions, scope, method,"
        " tags, members, config, goals"
    )

    def add_project(
        self,
        name: str,
        root: str,
        *,
        topic: str = "",
        description: str = "",
        discipline: str = "",
        status: str = "active",
        research_questions: list | None = None,
        scope: str = "",
        method: str = "",
        tags: list | None = None,
        members: list | None = None,
        config: dict | None = None,
        goals: list | None = None,
    ) -> dict[str, Any]:
        project_id = f"prj_{uuid.uuid4().hex[:12]}"
        now = _now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO projects"
                " (project_id, name, root, archived, topic, description, discipline,"
                "  status, completed_at, created_at, updated_at, research_questions,"
                "  scope, method, tags, members, config, goals)"
                " VALUES (?, ?, ?, 0, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    project_id, name, root, topic, description, discipline, status, now, now,
                    _json_dumps(research_questions or []), scope or "", method or "",
                    _json_dumps(tags or []), _json_dumps(members or []),
                    _json_dumps(config or {}), _json_dumps(goals or []),
                ),
            )
        return self.get_project(project_id)

    def get_project(self, project_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            f"SELECT {self._PROJECT_COLS} FROM projects WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown project {project_id}")
        return self._decode_project(dict(row))

    def list_projects(self, include_archived: bool = False) -> list[dict[str, Any]]:
        sql = f"SELECT {self._PROJECT_COLS} FROM projects"
        if not include_archived:
            sql += " WHERE archived = 0"
        sql += " ORDER BY created_at ASC"
        return [self._decode_project(dict(r)) for r in self.conn.execute(sql).fetchall()]

    @staticmethod
    def _decode_project(project: dict[str, Any]) -> dict[str, Any]:
        for key in ("research_questions", "tags", "members", "goals"):
            project[key] = json.loads(project.get(key) or "[]")
        project["config"] = json.loads(project.get("config") or "{}")
        return project

    def update_project(
        self,
        project_id: str,
        *,
        name: str | None = None,
        topic: str | None = None,
        description: str | None = None,
        discipline: str | None = None,
        research_questions: list | None = None,
        scope: str | None = None,
        method: str | None = None,
        tags: list | None = None,
        members: list | None = None,
        config: dict | None = None,
        goals: list | None = None,
    ) -> dict[str, Any]:
        fields, params = [], []
        for column, value in (
            ("name", name), ("topic", topic), ("description", description),
            ("discipline", discipline), ("scope", scope), ("method", method),
            ("research_questions", _json_dumps(research_questions) if research_questions is not None else None),
            ("tags", _json_dumps(tags) if tags is not None else None),
            ("members", _json_dumps(members) if members is not None else None),
            ("config", _json_dumps(config) if config is not None else None),
            ("goals", _json_dumps(goals) if goals is not None else None),
        ):
            if value is not None:
                fields.append(f"{column} = ?")
                params.append(value)
        if fields:
            fields.append("updated_at = ?")
            params.append(_now())
            params.append(project_id)
            with self.conn:
                self.conn.execute(
                    f"UPDATE projects SET {', '.join(fields)} WHERE project_id = ?",
                    params,
                )
        return self.get_project(project_id)

    def set_project_status(
        self, project_id: str, status: str, *, completed: bool = False
    ) -> dict[str, Any]:
        if status not in self.PROJECT_STATUSES:
            raise StoreError(f"unknown project status: {status}")
        with self.conn:
            self.conn.execute(
                "UPDATE projects SET status = ?, completed_at = ?, updated_at = ?,"
                " archived = ? WHERE project_id = ?",
                (status, _now() if completed else "", _now(), 1 if status == "archived" else 0,
                 project_id),
            )
        return self.get_project(project_id)

    def set_project_archived(self, project_id: str, archived: bool) -> dict[str, Any]:
        return self.set_project_status(project_id, "archived" if archived else "active")

    def search_projects(
        self,
        query: str,
        *,
        include_archived: bool = False,
    ) -> list[dict[str, Any]]:
        """Full-text-ish project search across name/topic/description/discipline/tags.

        Matching is case-insensitive substring; a blank query returns every project
        (subject to the archived filter) so callers can use one path for "list" and
        "search".
        """
        needle = (query or "").strip().lower()
        sql = f"SELECT {self._PROJECT_COLS} FROM projects"
        params: list[Any] = []
        predicates = []
        if not include_archived:
            predicates.append("archived = 0")
        if needle:
            like = f"%{needle}%"
            predicates.append(
                "(LOWER(name) LIKE ? OR LOWER(topic) LIKE ? OR LOWER(description) LIKE ?"
                " OR LOWER(discipline) LIKE ? OR LOWER(tags) LIKE ?)"
            )
            params.extend([like] * 5)
        if predicates:
            sql += " WHERE " + " AND ".join(predicates)
        sql += " ORDER BY created_at ASC"
        return [self._decode_project(dict(r)) for r in self.conn.execute(sql, params).fetchall()]

    # --------------------------------------------------------- phases / milestones
    def add_phase(
        self,
        project_id: str,
        title: str,
        *,
        description: str = "",
        order_index: int = 0,
    ) -> dict[str, Any]:
        phase_id = f"phs_{uuid.uuid4().hex[:12]}"
        now = _now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO project_phases"
                " (project_id, phase_id, title, description, order_index, status,"
                "  created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)",
                (project_id, phase_id, title, description, order_index, now, now),
            )
        return self.get_phase(project_id, phase_id)

    def get_phase(self, project_id: str, phase_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM project_phases WHERE project_id = ? AND phase_id = ?",
            (project_id, phase_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown phase {phase_id}")
        return dict(row)

    def list_phases(self, project_id: str) -> list[dict[str, Any]]:
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM project_phases WHERE project_id = ?"
                " ORDER BY order_index, created_at",
                (project_id,),
            ).fetchall()
        ]

    def set_phase_status(self, project_id: str, phase_id: str, status: str) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "UPDATE project_phases SET status = ?, updated_at = ?"
                " WHERE project_id = ? AND phase_id = ?",
                (status, _now(), project_id, phase_id),
            )
        return self.get_phase(project_id, phase_id)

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
        milestone_id = f"msl_{uuid.uuid4().hex[:12]}"
        now = _now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO project_milestones"
                " (project_id, milestone_id, phase_id, title, description,"
                "  workflow_stage, depends_on, status, achieved_at, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', '', ?, ?)",
                (
                    project_id, milestone_id, phase_id, title, description, workflow_stage,
                    json.dumps(depends_on or [], ensure_ascii=False), now, now,
                ),
            )
        return self.get_milestone(project_id, milestone_id)

    def get_milestone(self, project_id: str, milestone_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM project_milestones WHERE project_id = ? AND milestone_id = ?",
            (project_id, milestone_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown milestone {milestone_id}")
        item = dict(row)
        try:
            item["depends_on"] = json.loads(item.get("depends_on") or "[]")
        except json.JSONDecodeError:
            item["depends_on"] = []
        return item

    def list_milestones(self, project_id: str) -> list[dict[str, Any]]:
        return [
            self.get_milestone(project_id, r["milestone_id"])
            for r in self.conn.execute(
                "SELECT * FROM project_milestones WHERE project_id = ?"
                " ORDER BY created_at, milestone_id",
                (project_id,),
            ).fetchall()
        ]

    def set_milestone_status(
        self, project_id: str, milestone_id: str, status: str
    ) -> dict[str, Any]:
        if status not in ("pending", "in_progress", "achieved", "skipped"):
            raise StoreError(f"unknown milestone status: {status}")
        with self.conn:
            self.conn.execute(
                "UPDATE project_milestones SET status = ?, achieved_at = ?, updated_at = ?"
                " WHERE project_id = ? AND milestone_id = ?",
                (status, _now() if status == "achieved" else "", _now(), project_id, milestone_id),
            )
        return self.get_milestone(project_id, milestone_id)

    # ----------------------------------------------------------- collection items
    def add_collection_item(
        self,
        project_id: str,
        item_id: str,
        *,
        title: str = "",
        authors: list[str] | None = None,
        doi: str = "",
        doi_normalized: str = "",
        title_normalized: str = "",
        year: int | None = None,
        url: str = "",
        source_id: str = "",
        tags: list[str] | None = None,
        verification_state: str = "unverified",
    ) -> dict[str, Any]:
        now = _now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO project_collection_items"
                " (project_id, item_id, title, authors, doi, doi_normalized, title_normalized,"
                "  year, url, source_id, tags, verification_state, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    project_id, item_id, title,
                    json.dumps(list(authors or []), ensure_ascii=False), doi, doi_normalized,
                    title_normalized, year, url, source_id,
                    json.dumps(list(tags or []), ensure_ascii=False), verification_state, now, now,
                ),
            )
        return self.get_collection_item(project_id, item_id)

    def get_collection_item(self, project_id: str, item_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM project_collection_items WHERE project_id = ? AND item_id = ?",
            (project_id, item_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown collection item {item_id}")
        return self._decode_collection(dict(row))

    def _decode_collection(self, item: dict[str, Any]) -> dict[str, Any]:
        for key in ("authors", "tags"):
            try:
                item[key] = json.loads(item.get(key) or "[]")
            except json.JSONDecodeError:
                item[key] = []
        return item

    # ------------------------------------------------- RC12.5 project long-term memory
    def add_memory(
        self,
        project_id: str,
        kind: str,
        body: str,
        *,
        title: str = "",
        memory_id: str | None = None,
    ) -> dict[str, Any]:
        """Append a project-scoped memory entry.

        Memory is stored per project only - there is no project-less or
        global memory row, so two projects can never observe each other's
        context through this table.
        """
        if kind not in PROJECT_MEMORY_KINDS:
            raise StoreError(f"unknown project memory kind: {kind}")
        memory_id = memory_id or f"mem_{uuid.uuid4().hex[:12]}"
        now = _now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO project_memories"
                " (project_id, memory_id, kind, title, body, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (project_id, memory_id, kind, title, body, now, now),
            )
        return self.get_memory(project_id, memory_id)

    def get_memory(self, project_id: str, memory_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM project_memories WHERE project_id = ? AND memory_id = ?",
            (project_id, memory_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown project memory {memory_id}")
        return dict(row)

    def list_memories(
        self, project_id: str, *, kind: str | None = None
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM project_memories WHERE project_id = ?"
        params: list[Any] = [project_id]
        if kind:
            sql += " AND kind = ?"
            params.append(kind)
        sql += " ORDER BY created_at, memory_id"
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def update_memory(
        self, project_id: str, memory_id: str, *, title: str | None = None, body: str | None = None
    ) -> dict[str, Any]:
        self.get_memory(project_id, memory_id)
        fields, params = [], []
        if title is not None:
            fields.append("title = ?")
            params.append(title)
        if body is not None:
            fields.append("body = ?")
            params.append(body)
        if fields:
            fields.append("updated_at = ?")
            params.append(_now())
            params.extend([project_id, memory_id])
            with self.conn:
                self.conn.execute(
                    f"UPDATE project_memories SET {', '.join(fields)}"
                    " WHERE project_id = ? AND memory_id = ?",
                    params,
                )
        return self.get_memory(project_id, memory_id)

    # ------------------------------------------------------------- RC12.3 project risks
    def add_risk(
        self,
        project_id: str,
        title: str,
        *,
        detail: str = "",
        severity: str = "medium",
        risk_id: str | None = None,
    ) -> dict[str, Any]:
        if severity not in PROJECT_RISK_SEVERITIES:
            raise StoreError(f"unknown project risk severity: {severity}")
        risk_id = risk_id or f"rsk_{uuid.uuid4().hex[:12]}"
        now = _now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO project_risks"
                " (project_id, risk_id, title, detail, severity, status, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, 'open', ?, ?)",
                (project_id, risk_id, title, detail, severity, now, now),
            )
        return self.get_risk(project_id, risk_id)

    def get_risk(self, project_id: str, risk_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM project_risks WHERE project_id = ? AND risk_id = ?",
            (project_id, risk_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown project risk {risk_id}")
        return dict(row)

    def list_risks(self, project_id: str, *, status: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM project_risks WHERE project_id = ?"
        params: list[Any] = [project_id]
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY created_at, risk_id"
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def set_risk_status(self, project_id: str, risk_id: str, status: str) -> dict[str, Any]:
        if status not in PROJECT_RISK_STATUSES:
            raise StoreError(f"unknown project risk status: {status}")
        self.get_risk(project_id, risk_id)
        with self.conn:
            self.conn.execute(
                "UPDATE project_risks SET status = ?, updated_at = ?"
                " WHERE project_id = ? AND risk_id = ?",
                (status, _now(), project_id, risk_id),
            )
        return self.get_risk(project_id, risk_id)

    def list_collection(self, project_id: str) -> list[dict[str, Any]]:
        return [
            self._decode_collection(dict(r))
            for r in self.conn.execute(
                "SELECT * FROM project_collection_items WHERE project_id = ?"
                " ORDER BY created_at, item_id",
                (project_id,),
            ).fetchall()
        ]

    def find_collection_item(
        self, project_id: str, *, doi_normalized: str = "", title_normalized: str = ""
    ) -> dict[str, Any] | None:
        """Locate an existing item by DOI (preferred) or by normalized title (when no DOI)."""

        if doi_normalized:
            row = self.conn.execute(
                "SELECT * FROM project_collection_items WHERE project_id = ? AND doi_normalized = ?",
                (project_id, doi_normalized),
            ).fetchone()
        elif title_normalized:
            row = self.conn.execute(
                "SELECT * FROM project_collection_items WHERE project_id = ? AND title_normalized = ?",
                (project_id, title_normalized),
            ).fetchone()
        else:
            return None
        return self._decode_collection(dict(row)) if row is not None else None

    def update_collection_tags(
        self, project_id: str, item_id: str, tags: list[str]
    ) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "UPDATE project_collection_items SET tags = ?, updated_at = ?"
                " WHERE project_id = ? AND item_id = ?",
                (json.dumps(list(tags), ensure_ascii=False), _now(), project_id, item_id),
            )
        return self.get_collection_item(project_id, item_id)

    def remove_collection_item(self, project_id: str, item_id: str) -> None:
        with self.conn:
            self.conn.execute(
                "DELETE FROM project_collection_items WHERE project_id = ? AND item_id = ?",
                (project_id, item_id),
            )

    # ------------------------------------------------- RC13.2 collection metadata enrichment
    def update_collection_metadata(
        self,
        project_id: str,
        item_id: str,
        *,
        abstract: str | None = None,
        keywords: list[str] | None = None,
        citation_count: int | None = None,
        literature_type: str | None = None,
        data_source: str | None = None,
        source_trust: str | None = None,
        quality_score: float | None = None,
    ) -> dict[str, Any]:
        """Fill or refresh the RC13 metadata columns for one collection item.

        Each argument is applied only when it is not ``None``; passing ``None`` leaves the
        stored value untouched. Nothing here upgrades ``verification_state`` - metadata
        enrichment and DOI verification are independent facts.
        """

        fields: dict[str, Any] = {}
        if abstract is not None:
            fields["abstract"] = abstract
        if keywords is not None:
            fields["keywords"] = _json_dumps(list(keywords))
        if citation_count is not None:
            fields["citation_count"] = int(citation_count)
        if literature_type is not None:
            fields["literature_type"] = literature_type
        if data_source is not None:
            fields["data_source"] = data_source
        if source_trust is not None:
            fields["source_trust"] = source_trust
        if quality_score is not None:
            fields["quality_score"] = float(quality_score)
        if not fields:
            return self.get_collection_item(project_id, item_id)
        fields["updated_at"] = _now()
        assignments = ", ".join(f"{key} = ?" for key in fields)
        with self.conn:
            self.conn.execute(
                f"UPDATE project_collection_items SET {assignments}"
                " WHERE project_id = ? AND item_id = ?",
                (*fields.values(), project_id, item_id),
            )
        return self.get_collection_item(project_id, item_id)

    # --------------------------------------------- RC13.3 literature search history
    def add_search_record(
        self,
        project_id: str,
        search_id: str,
        *,
        query: str = "",
        strategy: str = "keyword",
        providers: list[str] | None = None,
        filters: dict[str, Any] | None = None,
        result_count: int = 0,
        elapsed_ms: int = 0,
        status: str = "ok",
    ) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "INSERT INTO literature_search_history"
                " (project_id, search_id, query, strategy, providers, filters,"
                "  result_count, elapsed_ms, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    project_id,
                    search_id,
                    query,
                    strategy,
                    _json_dumps(list(providers or [])),
                    _json_dumps(filters or {}),
                    int(result_count),
                    int(elapsed_ms),
                    status,
                    _now(),
                ),
            )
        return self.get_search_record(project_id, search_id)

    def _decode_search(self, record: dict[str, Any]) -> dict[str, Any]:
        defaults = {"providers": [], "filters": {}}
        for key, fallback in defaults.items():
            raw = record.get(key)
            if not raw:
                record[key] = fallback
                continue
            try:
                record[key] = json.loads(raw)
            except json.JSONDecodeError:
                record[key] = fallback
        return record

    def get_search_record(self, project_id: str, search_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM literature_search_history WHERE project_id = ? AND search_id = ?",
            (project_id, search_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown literature search {search_id}")
        return self._decode_search(dict(row))

    def list_search_history(self, project_id: str, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM literature_search_history WHERE project_id = ?"
            " ORDER BY created_at DESC LIMIT ?",
            (project_id, int(limit)),
        ).fetchall()
        return [self._decode_search(dict(r)) for r in rows]

    # ----------------------------------------------- RC13.5/RC13.6 literature notes
    def add_literature_note(
        self,
        project_id: str,
        item_id: str,
        note_id: str,
        *,
        body: str = "",
        kind: str = "note",
    ) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "INSERT INTO literature_notes"
                " (project_id, item_id, note_id, body, kind, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (project_id, item_id, note_id, body, kind, _now(), _now()),
            )
        return self.get_literature_note(project_id, item_id, note_id)

    def get_literature_note(self, project_id: str, item_id: str, note_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM literature_notes WHERE project_id = ? AND item_id = ? AND note_id = ?",
            (project_id, item_id, note_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown literature note {note_id}")
        return dict(row)

    def list_literature_notes(self, project_id: str, item_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM literature_notes WHERE project_id = ? AND item_id = ?"
            " ORDER BY created_at, note_id",
            (project_id, item_id),
        ).fetchall()
        return [dict(r) for r in rows]

    def update_literature_note(
        self, project_id: str, item_id: str, note_id: str, *, body: str, kind: str | None = None
    ) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "UPDATE literature_notes SET body = ?, kind = COALESCE(?, kind), updated_at = ?"
                " WHERE project_id = ? AND item_id = ? AND note_id = ?",
                (body, kind, _now(), project_id, item_id, note_id),
            )
        return self.get_literature_note(project_id, item_id, note_id)

    def remove_literature_note(self, project_id: str, item_id: str, note_id: str) -> None:
        with self.conn:
            self.conn.execute(
                "DELETE FROM literature_notes WHERE project_id = ? AND item_id = ? AND note_id = ?",
                (project_id, item_id, note_id),
            )

    # ------------------------------------------------------------ RC14 evidence graph extension
    def create_paper(
        self,
        project_id: str,
        paper_id: str,
        *,
        title: str = "",
        authors: Any = None,
        year: int | None = None,
        doi: str = "",
        venue: str = "",
        kind: str = "article",
        created_by: str = "",
    ) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "INSERT INTO papers (paper_id, project_id, title, authors, year, doi,"
                "  venue, kind, created_at, created_by) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    paper_id, project_id, title,
                    json.dumps(list(authors or []), ensure_ascii=False),
                    year, doi, venue, kind, _now(), created_by,
                ),
            )
        return self.get_paper(project_id, paper_id)

    def get_paper(self, project_id: str, paper_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM papers WHERE project_id = ? AND paper_id = ?",
            (project_id, paper_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown paper: {paper_id}")
        item = dict(row)
        try:
            item["authors"] = json.loads(item.get("authors") or "[]")
        except json.JSONDecodeError:
            item["authors"] = []
        return item

    def list_papers(self, project_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM papers WHERE project_id = ? ORDER BY created_at, paper_id",
            (project_id,),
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

    def create_research_question(
        self,
        project_id: str,
        question_id: str,
        *,
        text: str,
        kind: str = "question",
        created_by: str = "",
    ) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "INSERT INTO research_questions (question_id, project_id, text, kind,"
                "  created_at, created_by) VALUES (?,?,?,?,?,?)",
                (question_id, project_id, text, kind, _now(), created_by),
            )
        return self.get_research_question(project_id, question_id)

    def get_research_question(self, project_id: str, question_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM research_questions WHERE project_id = ? AND question_id = ?",
            (project_id, question_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown research question: {question_id}")
        return dict(row)

    def list_research_questions(self, project_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM research_questions WHERE project_id = ? ORDER BY created_at, question_id",
            (project_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def create_finding(
        self,
        project_id: str,
        finding_id: str,
        *,
        claim_id: str = "",
        statement: str,
        confidence: float = 0.0,
        created_by: str = "",
    ) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "INSERT INTO findings (finding_id, project_id, claim_id, statement,"
                "  confidence, created_at, created_by) VALUES (?,?,?,?,?,?,?)",
                (finding_id, project_id, claim_id, statement, confidence, _now(), created_by),
            )
        return self.get_finding(project_id, finding_id)

    def get_finding(self, project_id: str, finding_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM findings WHERE project_id = ? AND finding_id = ?",
            (project_id, finding_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown finding: {finding_id}")
        return dict(row)

    def list_findings(self, project_id: str, *, claim_id: str | None = None) -> list[dict[str, Any]]:
        if claim_id is None:
            rows = self.conn.execute(
                "SELECT * FROM findings WHERE project_id = ? ORDER BY created_at, finding_id",
                (project_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM findings WHERE project_id = ? AND claim_id = ? ORDER BY created_at, finding_id",
                (project_id, claim_id),
            ).fetchall()
        return [dict(row) for row in rows]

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
    ):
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
        except: item["question_ids"] = []
        try: item["variables"] = json.loads(item.get("variables") or "{}")
        except: item["variables"] = {}
        try: item["inclusion_criteria"] = json.loads(item.get("inclusion_criteria") or "[]")
        except: item["inclusion_criteria"] = []
        try: item["exclusion_criteria"] = json.loads(item.get("exclusion_criteria") or "[]")
        except: item["exclusion_criteria"] = []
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
            except: item["question_ids"] = []
            try: item["variables"] = json.loads(item.get("variables") or "{}")
            except: item["variables"] = {}
            try: item["inclusion_criteria"] = json.loads(item.get("inclusion_criteria") or "[]")
            except: item["inclusion_criteria"] = []
            try: item["exclusion_criteria"] = json.loads(item.get("exclusion_criteria") or "[]")
            except: item["exclusion_criteria"] = []
            out.append(item)
        return out

    def create_hypothesis(
        self, project_id, hypothesis_id, *, statement="", direction="positive", type="research_hypothesis",
        status="proposed", confidence=0.0, supporting_evidence=None, design_id="", created_by="",
    ):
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
        except: item["supporting_evidence"] = []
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
            except: item["supporting_evidence"] = []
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
    ):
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
        except: item["treatment_groups"] = []
        try: item["outcome_measures"] = json.loads(item.get("outcome_measures") or "[]")
        except: item["outcome_measures"] = []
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
            except: item["treatment_groups"] = []
            try: item["outcome_measures"] = json.loads(item.get("outcome_measures") or "[]")
            except: item["outcome_measures"] = []
            out.append(item)
        return out

    def create_research_gap(
        self, project_id, gap_id, *, domain="", description="",
        evidence_covered=None, evidence_missing=None, severity="medium", status="open",
        created_by="",
    ):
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
        except: item["evidence_covered"] = []
        try: item["evidence_missing"] = json.loads(item.get("evidence_missing") or "[]")
        except: item["evidence_missing"] = []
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
            except: item["evidence_covered"] = []
            try: item["evidence_missing"] = json.loads(item.get("evidence_missing") or "[]")
            except: item["evidence_missing"] = []
            out.append(item)
        return out

    # ---------------------------------------------------------------- RC16 data analysis
    def create_analysis_dataset(
        self, project_id, dataset_id, *, name="", kind="csv", path="", sha256="",
        rows_count=0, columns=None, created_by="",
    ):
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
        except: item["columns"] = []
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
            except: item["columns"] = []
            out.append(item)
        return out

    def create_analysis_run(
        self, project_id, run_id, *, dataset_id="", code="", code_sha256="", status="pending",
        result=None, stdout="", stderr="", elapsed_ms=0, reproducibility_key="",
        runner_version="", created_by="",
    ):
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
        except: item["result"] = {}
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
            except: item["result"] = {}
            out.append(item)
        return out

    def add_analysis_artifact(
        self, project_id, artifact_id, *, run_id, kind="file", path="", sha256="", size_bytes=0,
    ):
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

    def project_exists(self, project_id: str) -> bool:
        return (
            self.conn.execute(
                "SELECT 1 FROM projects WHERE project_id = ?", (project_id,)
            ).fetchone()
            is not None
        )

    # ----------------------------------------------------------------- tasks
    def add_task(
        self,
        project_id: str,
        title: str,
        kind: str = "local-exec",
        *,
        task_id: str | None = None,
    ) -> dict[str, Any]:
        task_id = task_id or f"task_{uuid.uuid4().hex[:12]}"
        now = _now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO tasks (task_id, project_id, title, state, kind, created_at, updated_at) "
                "VALUES (?, ?, ?, 'created', ?, ?, ?)",
                (task_id, project_id, title, kind, now, now),
            )
        return self.get_task(task_id)

    def get_task(self, task_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
        if row is None:
            raise StoreError(f"unknown task {task_id}")
        return dict(row)

    def list_tasks(self, project_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        sql = "SELECT * FROM tasks"
        params: list[Any] = []
        if project_id:
            sql += " WHERE project_id = ?"
            params.append(project_id)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def set_task_state(
        self,
        task_id: str,
        state: str,
        *,
        cancel_reason: str | None = None,
        error: str | None = None,
        worker_id: str | None = None,
        fencing_token: int | None = None,
    ) -> dict[str, Any]:
        current = str(self.get_task(task_id).get("state") or "")
        if current in TERMINAL_TASK_STATES:
            if current != state:
                raise StoreError(
                    f"task {task_id}: refused terminal transition {current} -> {state}"
                )
            return self.get_task(task_id)
        with self.conn:
            # When a task holds a lease, a non-engine writer must present the
            # matching worker id and fencing token before it can move the task.
            if worker_id is not None or fencing_token is not None:
                credentials: tuple[str, int] | None = (
                    (str(worker_id or ""), int(fencing_token or 0))
                    if worker_id is not None and fencing_token is not None
                    else None
                )
            else:
                credentials = self.lease_credentials(task_id)
            self._check_store_lease_tx(
                self.conn,
                task_id,
                worker_id=credentials[0] if credentials else None,
                fencing_token=credentials[1] if credentials else None,
            )
            self.conn.execute(
                "UPDATE tasks SET state = ?, updated_at = ?, "
                "cancel_reason = COALESCE(?, cancel_reason), error = COALESCE(?, error) "
                "WHERE task_id = ?",
                (state, _now(), cancel_reason, error, task_id),
            )
        return self.get_task(task_id)

    # ------------------------------------------------------------------ runs
    def add_run(
        self, task_id: str, attempt: int, command: str, cwd: str, state: str = "queued"
    ) -> dict[str, Any]:
        run_id = f"run_{uuid.uuid4().hex[:12]}"
        with self.conn:
            self.conn.execute(
                "INSERT INTO runs (run_id, task_id, attempt, command, cwd, state, started_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run_id, task_id, attempt, command, cwd, state, _now()),
            )
        return self.get_run(run_id)

    def get_run(self, run_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            raise StoreError(f"unknown run {run_id}")
        return dict(row)

    def next_attempt(self, task_id: str) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(MAX(attempt), 0) AS a FROM runs WHERE task_id = ?", (task_id,)
        ).fetchone()
        return int(row["a"]) + 1

    def update_run(self, run_id: str, **fields: Any) -> dict[str, Any]:
        allowed = {
            "state",
            "started_at",
            "finished_at",
            "ended_at",
            "exit_code",
            "pid",
            "error",
            "command",
            "timeout_seconds",
            "duration_ms",
            "stdout",
            "stderr",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise StoreError(f"cannot update run fields: {sorted(unknown)}")
        assignments = ", ".join(f"{k} = ?" for k in fields)
        with self.conn:
            self.conn.execute(
                f"UPDATE runs SET {assignments} WHERE run_id = ?", [*fields.values(), run_id]
            )
        return self.get_run(run_id)

    def runs_for_task(self, task_id: str) -> list[dict[str, Any]]:
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM runs WHERE task_id = ? ORDER BY attempt ASC", (task_id,)
            ).fetchall()
        ]

    # --------------------------------------------------------------- dag (v7)
    def add_dag_run(
        self, project_id: str, kind: str, state: str, goal: str, coord_task_id: str | None = None
    ) -> dict[str, Any]:
        dag_id = f"dag_{uuid.uuid4().hex[:12]}"
        now = _now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO dag_runs (dag_id, project_id, kind, state, goal, coord_task_id, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (dag_id, project_id, kind, state, goal, coord_task_id, now, now),
            )
        return self.get_dag_run(dag_id)

    def get_dag_run(self, dag_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM dag_runs WHERE dag_id = ?", (dag_id,)).fetchone()
        if row is None:
            raise StoreError(f"unknown dag run {dag_id}")
        return dict(row)

    def list_dag_runs(self, project_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        sql = "SELECT * FROM dag_runs"
        params: list[Any] = []
        if project_id:
            sql += " WHERE project_id = ?"
            params.append(project_id)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(int(limit))
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def set_dag_run_state(self, dag_id: str, state: str) -> dict[str, Any]:
        current = str(self.get_dag_run(dag_id).get("state") or "")
        if current in TERMINAL_DAG_STATES:
            if current != state:
                raise StoreError(
                    f"dag run {dag_id}: refused terminal transition {current} -> {state}"
                )
            return self.get_dag_run(dag_id)
        with self.conn:
            self.conn.execute(
                "UPDATE dag_runs SET state = ?, updated_at = ? WHERE dag_id = ?", (state, _now(), dag_id)
            )
        return self.get_dag_run(dag_id)

    def upsert_dag_node(self, dag_id: str, node: dict[str, Any]) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "INSERT INTO dag_nodes (dag_id, node_id, task_id, run_id, agent, title, depends_on, prompt, "
                "state, attempts, error, dispatched_at, started_at, finished_at, output_file, "
                "expected_output_files, output_sha256, output_bytes, work_dir, error_type, "
                "error_classification, error_traceback, priority, assignee, requires_approval,"
                " approval_state, outputs, log_path) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(dag_id, node_id) DO UPDATE SET "
                "task_id = excluded.task_id, run_id = excluded.run_id, prompt = excluded.prompt, state = excluded.state, "
                "attempts = excluded.attempts, error = excluded.error, "
                "dispatched_at = excluded.dispatched_at, started_at = excluded.started_at, "
                "finished_at = excluded.finished_at, output_file = excluded.output_file, "
                "expected_output_files = excluded.expected_output_files, "
                "output_sha256 = excluded.output_sha256, output_bytes = excluded.output_bytes, "
                "work_dir = excluded.work_dir, error_type = excluded.error_type, "
                "error_classification = excluded.error_classification, "
                "error_traceback = excluded.error_traceback, priority = excluded.priority,"
                " assignee = excluded.assignee, requires_approval = excluded.requires_approval,"
                " approval_state = excluded.approval_state, outputs = excluded.outputs,"
                " log_path = excluded.log_path",
                (
                    dag_id,
                    node["node_id"],
                    node.get("task_id") or None,
                    node.get("run_id") or None,
                    node["agent"],
                    node["title"],
                    json.dumps(node.get("depends_on") or [], ensure_ascii=False),
                    node.get("prompt") or "",
                    node.get("state") or "pending",
                    int(node.get("attempts") or 0),
                    node.get("error") or None,
                    node.get("dispatched_at") or None,
                    node.get("started_at") or None,
                    node.get("finished_at") or None,
                    node.get("output_file") or None,
                    json.dumps(node.get("expected_output_files") or [], ensure_ascii=False),
                    node.get("output_sha256") or None,
                    int(node["output_bytes"]) if node.get("output_bytes") is not None else None,
                    node.get("work_dir") or None,
                    node.get("error_type") or None,
                    node.get("error_classification") or None,
                    node.get("error_traceback") or None,
                    int(node.get("priority") or 0),
                    node.get("assignee") or "",
                    1 if node.get("requires_approval") else 0,
                    node.get("approval_state") or "",
                    json.dumps(node.get("outputs") or [], ensure_ascii=False),
                    node.get("log_path") or "",
                ),
            )
        return self.get_dag_node(dag_id, node["node_id"])

    def get_dag_node(self, dag_id: str, node_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM dag_nodes WHERE dag_id = ? AND node_id = ?", (dag_id, node_id)
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown dag node {node_id} in {dag_id}")
        return self._decode_dag_node(dict(row))

    def list_dag_nodes(self, dag_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM dag_nodes WHERE dag_id = ?", (dag_id,)).fetchall()
        return [self._decode_dag_node(dict(r)) for r in rows]

    @staticmethod
    def _decode_dag_node(item: dict[str, Any]) -> dict[str, Any]:
        item["depends_on"] = json.loads(item.get("depends_on") or "[]")
        item["expected_output_files"] = json.loads(item.get("expected_output_files") or "[]")
        item["outputs"] = json.loads(item.get("outputs") or "[]")
        item["requires_approval"] = int(item.get("requires_approval") or 0)
        return item

    def patch_dag_node(
        self,
        dag_id: str,
        node_id: str,
        *,
        title: str | None = None,
        prompt: str | None = None,
        agent: str | None = None,
        depends_on: list | None = None,
        priority: int | None = None,
        assignee: str | None = None,
        requires_approval: bool | None = None,
        outputs: list | None = None,
        log_path: str | None = None,
    ) -> dict[str, Any]:
        """Update the RC12.4 node control surface without touching execution state.

        Only planning metadata is writable here: ``state``, ``attempts`` and the
        run bindings belong to the scheduler and are refused.
        """
        node = self.get_dag_node(dag_id, node_id)
        fields: list[str] = []
        params: list[Any] = []
        for column, value in (
            ("title", title), ("prompt", prompt), ("agent", agent),
            ("priority", priority), ("assignee", assignee), ("log_path", log_path),
            ("depends_on", _json_dumps(depends_on) if depends_on is not None else None),
            ("outputs", _json_dumps(outputs) if outputs is not None else None),
            ("requires_approval", (1 if requires_approval else 0) if requires_approval is not None else None),
        ):
            if value is not None:
                fields.append(f"{column} = ?")
                params.append(value)
        if fields:
            params.extend([dag_id, node_id])
            with self.conn:
                self.conn.execute(
                    f"UPDATE dag_nodes SET {', '.join(fields)}"
                    " WHERE dag_id = ? AND node_id = ?",
                    params,
                )
        return self.get_dag_node(dag_id, node_id)

    def set_dag_run_paused(self, dag_id: str, paused: bool) -> dict[str, Any]:
        """Toggle the RC12.4 human pause/resume switch on a non-terminal DAG run."""
        run = self.get_dag_run(dag_id)
        if str(run.get("state")) in TERMINAL_DAG_STATES:
            raise StoreError(f"dag run {dag_id} is terminal and cannot be paused")
        with self.conn:
            self.conn.execute(
                "UPDATE dag_runs SET paused = ?, updated_at = ? WHERE dag_id = ?",
                (1 if paused else 0, _now(), dag_id),
            )
        return self.get_dag_run(dag_id)

    def set_dag_node_approval(
        self, dag_id: str, node_id: str, state: str
    ) -> dict[str, Any]:
        if state not in {"", "pending", "approved", "rejected"}:
            raise StoreError(f"unknown dag node approval state: {state}")
        self.get_dag_node(dag_id, node_id)
        with self.conn:
            self.conn.execute(
                "UPDATE dag_nodes SET approval_state = ? WHERE dag_id = ? AND node_id = ?",
                (state, dag_id, node_id),
            )
        return self.get_dag_node(dag_id, node_id)

    def set_dag_manifest_path(self, dag_id: str, manifest_path: str) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "UPDATE dag_runs SET manifest_path = ?, updated_at = ? WHERE dag_id = ?",
                (manifest_path, _now(), dag_id),
            )
        return self.get_dag_run(dag_id)

    def recover_dags(self) -> list[str]:
        """Mark any DAG left running by a crash as interrupted (honest state)."""
        affected: list[str] = []
        with self.conn:
            for row in self.conn.execute(
                "SELECT dag_id, coord_task_id FROM dag_runs "
                "WHERE state IN ('created', 'running', 'cancelling', 'paused')"
            ).fetchall():
                dag_id = row["dag_id"]
                self.conn.execute("UPDATE dag_runs SET state = 'interrupted', updated_at = ? WHERE dag_id = ?", (_now(), dag_id))
                for node in self.conn.execute(
                    "SELECT node_id FROM dag_nodes WHERE dag_id = ? AND state IN "
                    "('pending','ready','running','waiting_dependency','retrying')",
                    (dag_id,),
                ).fetchall():
                    self.conn.execute(
                        "UPDATE dag_nodes SET state = 'interrupted', finished_at = ? WHERE dag_id = ? AND node_id = ?",
                        (_now(), dag_id, node["node_id"]),
                    )
                coord = row["coord_task_id"]
                if coord:
                    task_row = self.conn.execute(
                        "SELECT state FROM tasks WHERE task_id = ?", (coord,)
                    ).fetchone()
                    if task_row is not None and task_row["state"] not in TERMINAL_TASK_STATES:
                        self.conn.execute(
                            "UPDATE tasks SET state = 'interrupted', updated_at = ? WHERE task_id = ?",
                            (_now(), coord),
                        )
                affected.append(dag_id)
        return affected

    # ------------------------------------------------------------ pricing (v7)
    def save_model_pricing(
        self,
        model: str,
        *,
        input_price_per_1k: float | None,
        output_price_per_1k: float | None,
        cache_price_per_1k: float | None,
        currency: str = "USD",
        source: str = "manual",
    ) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO model_pricing "
                "(model, input_price_per_1k, output_price_per_1k, cache_price_per_1k, currency, source, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (model, input_price_per_1k, output_price_per_1k, cache_price_per_1k, currency, source, _now()),
            )
        return self.get_model_pricing(model)

    def get_model_pricing(self, model: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM model_pricing WHERE model = ?", (model,)).fetchone()
        return dict(row) if row else None

    def list_model_pricing(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM model_pricing ORDER BY model").fetchall()]

    # ---------------------------------------------------------------- events
    def append_events(
        self,
        events: Iterable[dict[str, Any]],
        *,
        worker_id: str | None = None,
        fencing_token: int | None = None,
    ) -> int:
        """Append events, allocating a gapless seq per task when none is given.

        Concurrency-safe: the allocation and the insert happen in one
        ``BEGIN IMMEDIATE`` transaction, so two threads can never hand out the
        same seq for the same task. Only newly inserted rows are counted; an
        identical retry is a no-op and returns 0 for that event.

        When a task currently holds a lease, callers that supply
        ``worker_id``/``fencing_token`` are checked against it. This is the
        direct-store path; the durable engine's own event writes validate the
        lease before entering the transaction.
        """
        items = list(events)
        if not items:
            return 0
        # A pre-v23 (v22 baseline) event table has no hash-chain columns. Keep the
        # legacy insert path working there so callers never break just because
        # the durable hardening has not been applied yet.
        if not self._events_has_hash_chain():
            return self._append_events_legacy(items)
        inserted = 0
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            for ev in items:
                task_id = str(ev["task_id"])
                if worker_id is not None or fencing_token is not None:
                    credentials: tuple[str, int] | None = (
                        (str(worker_id or ""), int(fencing_token or 0))
                        if worker_id is not None and fencing_token is not None
                        else None
                    )
                else:
                    credentials = self.lease_credentials(task_id)
                self._check_store_lease_tx(
                    self.conn,
                    task_id,
                    worker_id=credentials[0] if credentials else None,
                    fencing_token=credentials[1] if credentials else None,
                )
                # Legacy callers use seq=0 (or omit it) to mean "allocate the
                # next sequence". Only a positive explicit seq is treated as
                # an exact, immutable position request.
                requested_seq = ev.get("seq")
                if requested_seq in (None, "") or int(requested_seq) <= 0:
                    requested_seq = None
                result = self.append_event_tx(
                    self.conn,
                    task_id=task_id,
                    run_id=str(ev.get("run_id") or ""),
                    seq=requested_seq,
                    at=ev.get("at") or _now(),
                    event_type=str(ev["type"]),
                    payload=ev.get("payload", {}),
                    raw_event_type=ev.get("raw_event_type"),
                )
                inserted += 1 if result["inserted"] else 0
        return inserted

    def _events_has_hash_chain(self) -> bool:
        """True when the ``events`` table carries the v23 hash-chain columns."""
        return "content_hash" in self._table_columns("events")

    def _append_events_legacy(self, items: list[dict[str, Any]]) -> int:
        """Pre-v23 event insert: gapless seq, no hash chain."""
        rows = []
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            counters: dict[str, int] = {}
            for ev in items:
                task_id = ev["task_id"]
                if task_id not in counters:
                    row = self.conn.execute(
                        "SELECT COALESCE(MAX(seq), 0) AS last FROM events WHERE task_id = ?",
                        (task_id,),
                    ).fetchone()
                    counters[task_id] = int(row["last"])
                given = int(ev.get("seq") or 0)
                if given > 0:
                    counters[task_id] = max(counters[task_id], given)
                    seq = given
                else:
                    counters[task_id] += 1
                    seq = counters[task_id]
                payload = ev.get("payload", {})
                rows.append(
                    (
                        task_id,
                        ev.get("run_id") or "",
                        seq,
                        ev.get("at") or _now(),
                        ev["type"],
                        json.dumps(payload, ensure_ascii=False),
                        ev.get("raw_event_type"),
                    )
                )
            self.conn.executemany(
                "INSERT OR REPLACE INTO events "
                "(task_id, run_id, seq, at, type, payload, raw_event_type) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        return len(rows)

    def _check_store_lease_tx(
        self,
        conn: sqlite3.Connection,
        task_id: str,
        *,
        worker_id: str | None,
        fencing_token: int | None,
    ) -> None:
        """Validate a non-engine writer against the task's current lease."""
        try:
            row = conn.execute(
                "SELECT lease_owner, lease_expires_at, fencing_token FROM tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
        except sqlite3.OperationalError:
            # Pre-v22 schema (for example during a rollback test): leases do not
            # exist yet, so there is nothing to fence.
            return
        if row is None or not row["lease_owner"]:
            return
        if not worker_id or fencing_token is None:
            raise StoreError(
                f"LEASE_NOT_HELD: task {task_id!r} is leased by {row['lease_owner']!r}; "
                "the writer did not present a worker id and fencing token"
            )
        expires = row["lease_expires_at"]
        try:
            expired = expires is None or _parse_store_ts(str(expires)) <= datetime.now(timezone.utc)
        except ValueError:
            expired = True
        if expired:
            raise StoreError(f"LEASE_EXPIRED: task {task_id!r} lease has expired")
        if not worker_id or str(row["lease_owner"]) != str(worker_id):
            raise StoreError(
                f"LEASE_NOT_HELD: task {task_id!r} is leased by {row['lease_owner']!r}"
            )
        if fencing_token is None or int(row["fencing_token"] or 0) != int(fencing_token):
            raise StoreError(f"FENCING_TOKEN_STALE: task {task_id!r} rejected the fence")

    def remember_lease(self, task_id: str, worker_id: str, fencing_token: int) -> None:
        with self._lease_lock:
            self._lease_credentials[str(task_id)] = (str(worker_id), int(fencing_token))

    def forget_lease(self, task_id: str) -> None:
        with self._lease_lock:
            self._lease_credentials.pop(str(task_id), None)

    def lease_credentials(self, task_id: str) -> tuple[str, int] | None:
        with self._lease_lock:
            return self._lease_credentials.get(str(task_id))

    @staticmethod
    def _canonical_payload_json(raw: Any) -> str:
        """Canonical JSON for a stored payload; unparseable text is hashed verbatim."""
        try:
            value = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, json.JSONDecodeError):
            return str(raw)
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
        )

    @staticmethod
    def event_content_hash(
        *,
        event_id: str,
        task_id: str,
        run_id: str,
        seq: int,
        at: str,
        event_type: str,
        payload_json: str,
        raw_event_type: str | None,
        prev_hash: str,
    ) -> str:
        body = json.dumps(
            {
                "event_id": event_id,
                "task_id": task_id,
                "run_id": run_id,
                "seq": int(seq),
                "at": at,
                "type": event_type,
                "payload": payload_json,
                "raw_event_type": raw_event_type or "",
                "prev_hash": prev_hash or "",
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            default=str,
        )
        return hashlib.sha256(body.encode("utf-8")).hexdigest()

    def append_event_tx(
        self,
        conn: sqlite3.Connection,
        *,
        task_id: str,
        run_id: str = "",
        seq: int | None = None,
        at: str | None = None,
        event_type: str,
        payload: Any = None,
        raw_event_type: str | None = None,
    ) -> dict[str, Any]:
        """Append one event inside the caller's transaction.

        Immutability contract:

        * A sequence number is allocated as ``MAX(seq) + 1`` unless the caller
          supplies exactly that value. A caller may never fill a gap or replace
          an existing row.
        * Re-sending the same ``(task_id, seq)`` with the same semantic content
          is an idempotent no-op. The server-assigned timestamp of the first
          write wins.
        * A different payload at an existing sequence raises ``EVENT_IMMUTABLE``.
        * The row carries ``event_id``, ``prev_hash`` and ``content_hash``; the
          per-task ``event_heads`` row records the tail.
        """
        last = conn.execute(
            "SELECT COALESCE(MAX(seq), 0) AS last FROM events WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        max_seq = int(last["last"] or 0)
        if seq is None:
            resolved_seq = max_seq + 1
        else:
            resolved_seq = int(seq)
            if resolved_seq < 1:
                raise StoreError(f"EVENT_SEQ_INVALID: seq must be >= 1, got {resolved_seq}")
            if resolved_seq > max_seq + 1:
                raise StoreError(
                    f"EVENT_SEQ_GAP: task {task_id!r} has max seq {max_seq}; "
                    f"cannot append seq {resolved_seq}"
                )
        payload_json = json.dumps(
            payload if payload is not None else {},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            default=str,
        )
        existing = conn.execute(
            "SELECT task_id, run_id, seq, at, type, payload, raw_event_type, "
            "event_id, prev_hash, content_hash FROM events "
            "WHERE task_id = ? AND seq = ?",
            (task_id, resolved_seq),
        ).fetchone()
        if existing is not None:
            same = (
                str(existing["type"] or "") == str(event_type or "")
                and self._canonical_payload_json(existing["payload"]) == payload_json
                and (not run_id or str(existing["run_id"] or "") == str(run_id))
                and (
                    raw_event_type is None
                    or str(existing["raw_event_type"] or "") == str(raw_event_type)
                )
            )
            if same:
                return {
                    "seq": resolved_seq,
                    "event_id": str(existing["event_id"] or ""),
                    "prev_hash": str(existing["prev_hash"] or ""),
                    "content_hash": str(existing["content_hash"] or ""),
                    "inserted": False,
                    "duplicate": True,
                }
            raise StoreError(
                f"EVENT_IMMUTABLE: task {task_id!r} seq {resolved_seq} already exists "
                "with different content"
            )
        if resolved_seq <= max_seq:
            raise StoreError(
                f"EVENT_SEQ_CONFLICT: task {task_id!r} seq {resolved_seq} is inside history "
                "but no row exists; backfilling a gap is forbidden"
            )
        previous = conn.execute(
            "SELECT content_hash FROM events WHERE task_id = ? AND seq = ?",
            (task_id, resolved_seq - 1),
        ).fetchone()
        prev_hash = str(previous["content_hash"] or "") if previous is not None else ""
        if previous is not None and not prev_hash:
            raise StoreError(
                f"EVENT_CHAIN_BROKEN: task {task_id!r} seq {resolved_seq - 1} has no content hash"
            )
        event_id = f"evt_{uuid.uuid4().hex}"
        resolved_at = at or _now()
        content_hash = self.event_content_hash(
            event_id=event_id,
            task_id=task_id,
            run_id=str(run_id or ""),
            seq=resolved_seq,
            at=resolved_at,
            event_type=str(event_type or ""),
            payload_json=payload_json,
            raw_event_type=raw_event_type,
            prev_hash=prev_hash,
        )
        conn.execute(
            "INSERT INTO events "
            "(task_id, run_id, seq, at, type, payload, raw_event_type, event_id, prev_hash, content_hash) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                task_id,
                run_id or "",
                resolved_seq,
                resolved_at,
                event_type,
                payload_json,
                raw_event_type,
                event_id,
                prev_hash,
                content_hash,
            ),
        )
        conn.execute(
            "INSERT INTO event_heads (task_id, seq, event_id, content_hash, updated_at) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT(task_id) DO UPDATE SET "
            "seq = excluded.seq, event_id = excluded.event_id, "
            "content_hash = excluded.content_hash, updated_at = excluded.updated_at",
            (task_id, resolved_seq, event_id, content_hash, resolved_at),
        )
        return {
            "seq": resolved_seq,
            "event_id": event_id,
            "prev_hash": prev_hash,
            "content_hash": content_hash,
            "inserted": True,
            "duplicate": False,
        }

    def events_page(
        self, task_id: str, run_id: str | None = None, since_seq: int = 0, limit: int = 500
    ) -> list[dict[str, Any]]:
        """Events after ``since_seq`` for one task (optionally one run), ordered by seq."""
        sql = "SELECT * FROM events WHERE task_id = ? AND seq > ?"
        params: list[Any] = [task_id, int(since_seq)]
        if run_id:
            sql += " AND run_id = ?"
            params.append(run_id)
        sql += " ORDER BY seq ASC LIMIT ?"
        params.append(int(limit))
        out = []
        for row in self.conn.execute(sql, params).fetchall():
            item = dict(row)
            try:
                item["payload"] = json.loads(item["payload"])
            except json.JSONDecodeError:
                item["payload"] = {"_unparseable": item["payload"]}
            # The API speaks the full rf.task.event.v1 record, not a DB row.
            item["schema"] = SCHEMA
            item["source"] = {
                "runtime": item.pop("source_runtime", None) or "harness",
                "raw_event_type": item.pop("source_raw_event_type", None),
                "raw_event_id": item.pop("source_raw_event_id", None),
            }
            item.setdefault("ts", item.get("at"))
            out.append(item)
        return out

    def last_seq(self, task_id: str, run_id: str | None = None) -> int:
        sql = "SELECT COALESCE(MAX(seq), 0) AS s FROM events WHERE task_id = ?"
        params: list[Any] = [task_id]
        if run_id:
            sql += " AND run_id = ?"
            params.append(run_id)
        row = self.conn.execute(sql, params).fetchone()
        return int(row["s"] or 0)

    def event_count(self, task_id: str, run_id: str | None = None) -> int:
        sql = "SELECT COUNT(*) AS c FROM events WHERE task_id = ?"
        params: list[Any] = [task_id]
        if run_id:
            sql += " AND run_id = ?"
            params.append(run_id)
        row = self.conn.execute(sql, params).fetchone()
        return int(row["c"] or 0)

    # ------------------------------------------------------------- artifacts
    def upsert_artifact(
        self,
        project_id: str,
        rel_path: str,
        *,
        sha256: str,
        size_bytes: int,
        mime: str,
        task_id: str | None = None,
        run_id: str | None = None,
        source_event: str | None = None,
    ) -> dict[str, Any]:
        """Index a file; a changed hash produces a new artifact row (history is kept)."""
        existing = self.conn.execute(
            "SELECT * FROM artifacts WHERE project_id = ? AND rel_path = ? AND sha256 = ?",
            (project_id, rel_path, sha256),
        ).fetchone()
        if existing is not None:
            item = dict(existing)
            if size_bytes != item["size_bytes"]:
                with self.conn:
                    self.conn.execute(
                        "UPDATE artifacts SET size_bytes = ? WHERE artifact_id = ?",
                        (size_bytes, item["artifact_id"]),
                    )
                item["size_bytes"] = size_bytes
            item["created"] = False
            return item
        artifact_id = f"art_{uuid.uuid4().hex[:12]}"
        with self.conn:
            self.conn.execute(
                "INSERT INTO artifacts (artifact_id, project_id, task_id, run_id, rel_path, mime, "
                "size_bytes, sha256, created_at, source_event) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    artifact_id,
                    project_id,
                    task_id,
                    run_id,
                    rel_path,
                    mime,
                    int(size_bytes),
                    sha256,
                    _now(),
                    source_event,
                ),
            )
        row = dict(
            self.conn.execute(
                "SELECT * FROM artifacts WHERE artifact_id = ?", (artifact_id,)
            ).fetchone()
        )
        row["created"] = True
        return row

    def list_artifacts(
        self, project_id: str, run_id: str | None = None, limit: int = 200
    ) -> list[dict[str, Any]]:
        if run_id:
            return [
                dict(r)
                for r in self.conn.execute(
                    "SELECT * FROM artifacts WHERE project_id = ? AND run_id = ? "
                    "ORDER BY created_at DESC LIMIT ?",
                    (project_id, run_id, limit),
                )
            ]
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM artifacts WHERE project_id = ? ORDER BY created_at DESC LIMIT ?",
                (project_id, int(limit)),
            ).fetchall()
        ]

    # ------------------------------------------------------------- approvals
    def request_approval(
        self, task_id: str, run_id: str, kind: str, detail: Any
    ) -> dict[str, Any]:
        approval_id = f"apr_{uuid.uuid4().hex[:12]}"
        with self.conn:
            self.conn.execute(
                "INSERT INTO approvals (approval_id, task_id, run_id, kind, detail, decision, requested_at) "
                "VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                (approval_id, task_id, run_id, kind, json.dumps(detail, ensure_ascii=False), _now()),
            )
        return self.get_approval(approval_id)

    def get_approval(self, approval_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown approval {approval_id}")
        item = dict(row)
        try:
            item["detail"] = json.loads(item["detail"])
        except json.JSONDecodeError:
            pass
        return item

    def decide_approval(self, approval_id: str, decision: str, note: str | None = None) -> dict[str, Any]:
        if decision not in ("approved", "denied"):
            raise StoreError("decision must be approved or denied")
        # Atomic conditional update: two concurrent deciders cannot both win —
        # only the first UPDATE that still sees decision='pending' takes effect;
        # rowcount==0 means another decider already decided (idempotent read-back).
        with self.conn:
            cursor = self.conn.execute(
                "UPDATE approvals SET decision = ?, decided_at = ?, note = ? "
                "WHERE approval_id = ? AND decision = 'pending'",
                (decision, _now(), note, approval_id),
            )
            if cursor.rowcount == 0:
                # Either already decided (idempotent) or unknown id; get_approval
                # raises StoreError for the latter and returns the row otherwise.
                return self.get_approval(approval_id)
        return self.get_approval(approval_id)

    def pending_approvals(self, task_id: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM approvals WHERE decision = 'pending'"
        params: list[Any] = []
        if task_id:
            sql += " AND task_id = ?"
            params.append(task_id)
        rows = self.conn.execute(sql + " ORDER BY requested_at ASC", params).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            try:
                item["detail"] = json.loads(item["detail"])
            except json.JSONDecodeError:
                pass
            out.append(item)
        return out

    # -------------------------------------------------------------- settings
    def list_settings(self, prefix: str = "") -> list[dict[str, str]]:
        if prefix:
            rows = self.conn.execute(
                "SELECT key, value FROM settings WHERE key LIKE ? ORDER BY key", (prefix + "%",)
            ).fetchall()
        else:
            rows = self.conn.execute("SELECT key, value FROM settings ORDER BY key").fetchall()
        return [{"key": row["key"], "value": row["value"]} for row in rows]

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    # ---------------------------------------------- P0 cost protection (v11)

    def record_llm_call(self, entry: dict[str, Any]) -> int:
        """Append one request-level audit row. Never carries a credential."""
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO llm_call_log (request_id, trace_id, dag_id, task_id, agent_name, "
                "provider, model, created_at, input_tokens, output_tokens, cached_tokens, "
                "estimated_cost, actual_cost, latency_ms, http_status, retry_count, status, reason) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(entry.get("request_id") or ""),
                    str(entry.get("trace_id") or ""),
                    entry.get("dag_id"),
                    entry.get("task_id"),
                    entry.get("agent_name"),
                    entry.get("provider"),
                    entry.get("model"),
                    entry.get("created_at") or _now(),
                    int(entry.get("input_tokens") or 0),
                    int(entry.get("output_tokens") or 0),
                    int(entry.get("cached_tokens") or 0),
                    entry.get("estimated_cost"),
                    entry.get("actual_cost"),
                    entry.get("latency_ms"),
                    entry.get("http_status"),
                    int(entry.get("retry_count") or 0),
                    str(entry.get("status") or "ok"),
                    entry.get("reason"),
                ),
            )
            return int(cur.lastrowid or 0)

    def list_llm_calls(self, task_id: str | None = None, dag_id: str | None = None,
                       limit: int = 200) -> list[dict[str, Any]]:
        sql = "SELECT * FROM llm_call_log"
        params: list[Any] = []
        clauses: list[str] = []
        if task_id:
            clauses.append("task_id = ?")
            params.append(task_id)
        if dag_id:
            clauses.append("dag_id = ?")
            params.append(dag_id)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(int(limit))
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def get_budget_state(self, day: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM budget_state WHERE day = ?", (day,)).fetchone()
        if row is None:
            return {
                "day": day,
                "daily_spent_cny": 0.0,
                "daily_spent_tokens": 0,
                "circuit_state": "CLOSED",
                "warned_at": None,
                "updated_at": "",
            }
        return dict(row)

    def _upsert_budget_state(self, day: str, *, spent_cny: float, spent_tokens: int,
                             circuit_state: str, warned_at: str | None) -> None:
        """Write the day's budget row.

        Uses a raw ``INSERT .. ON CONFLICT`` with no implicit transaction: this is
        called from inside the :class:`~runtime.costguard.budget.CostGuard` write
        transaction, and an ``with self.conn:`` here would commit that outer
        ``BEGIN IMMEDIATE`` half-way through the reserve/settle and break atomicity.
        """
        self.conn.execute(
            "INSERT INTO budget_state (day, daily_spent_cny, daily_spent_tokens, "
            "circuit_state, warned_at, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(day) DO UPDATE SET daily_spent_cny = excluded.daily_spent_cny, "
            "daily_spent_tokens = excluded.daily_spent_tokens, "
            "circuit_state = excluded.circuit_state, warned_at = excluded.warned_at, "
            "updated_at = excluded.updated_at",
            (day, float(spent_cny), int(spent_tokens), circuit_state, warned_at, _now()),
        )

    def set_budget_state(self, day: str, *, spent_cny: float, spent_tokens: int,
                         circuit_state: str, warned_at: str | None = None) -> dict[str, Any]:
        # Standalone convenience wrapper. The CostGuard calls ``_upsert_budget_state``
        # directly so its writes join the guard's single transaction.
        with self.conn:
            self._upsert_budget_state(
                day, spent_cny=spent_cny, spent_tokens=spent_tokens,
                circuit_state=circuit_state, warned_at=warned_at,
            )
        return self.get_budget_state(day)

    def append_budget_ledger(self, *, day: str, scope: str, ref_id: str, action: str,
                             task_id: str | None = None,
                             amount_cny: float = 0.0, tokens: int = 0,
                             note: str | None = None) -> int:
        """One append-only ledger row. Callers must hold the write transaction so
        the reserve + ledger + state update stay atomic."""
        cur = self.conn.execute(
            "INSERT INTO budget_ledger (at, day, scope, task_id, ref_id, action, amount_cny, tokens, note) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (_now(), day, scope, task_id, ref_id, action, float(amount_cny), int(tokens), note),
        )
        return int(cur.lastrowid or 0)

    def task_budget_spend(self, day: str, task_id: str) -> float:
        """Sum of settled amounts for one task on one day, rebuilt from the ledger.

        The per-task spend lives in the process-local guard, but reconstructing it
        from the durable ledger is what makes a per-task budget survive a sidecar
        restart without silently handing the task a fresh allowance.
        """
        row = self.conn.execute(
            "SELECT COALESCE(SUM(amount_cny), 0.0) AS spent FROM budget_ledger "
            "WHERE day = ? AND task_id = ? AND action = 'settle'",
            (day, task_id),
        ).fetchone()
        return float(row["spent"] if row else 0.0)

    def list_budget_ledger(self, day: str, scope: str | None = None,
                           limit: int = 200) -> list[dict[str, Any]]:
        sql = "SELECT * FROM budget_ledger WHERE day = ?"
        params: list[Any] = [day]
        if scope:
            sql += " AND scope = ?"
            params.append(scope)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(int(limit))
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]


    def recover_interrupted(self) -> list[str]:
        """Runs left in a live state by a crash become interrupted, not complete.

        The process that owned them is gone, so there is no evidence the work
        finished; the honest state is "interrupted" and it is recoverable.
        """
        rows = [
            dict(r)
            for r in self.conn.execute(
                "SELECT run_id, task_id FROM runs "
                "WHERE state IN ('queued', 'running', 'waiting_approval', 'cancelling')"
            )
        ]
        for row in rows:
            try:
                self.update_run(row["run_id"], state="interrupted", finished_at=_now())
            except Exception:  # noqa: BLE001 - one damaged row must not stop recovery
                pass
            try:
                if self.get_task(row["task_id"])["state"] in (
                    "created",
                    "queued",
                    "pending",
                    "running",
                    "waiting_approval",
                    "paused",
                    "cancelling",
                ):
                    self.set_task_state(row["task_id"], "interrupted")
            except StoreError:
                # A terminal task is immutable; recovery must never rewrite it.
                continue
        return [row["run_id"] for row in rows]

    # ---------------------------------------------------------- extensions (v4)

    def upsert_extension(
        self,
        extension_id: str,
        kind: str,
        name: str,
        version: str,
        digest: str,
        state: str,
        *,
        licence: str = "unknown",
        publisher: str = "unknown",
        detail: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = _now()
        row = self.conn.execute(
            "SELECT installed_at FROM extensions WHERE extension_id = ?", (extension_id,)
        ).fetchone()
        installed_at = row["installed_at"] if row else now
        with self.conn:
            self.conn.execute(
                """INSERT INTO extensions
                   (extension_id, kind, name, version, hash, state, licence, publisher, detail,
                    installed_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(extension_id) DO UPDATE SET
                   kind = excluded.kind, name = excluded.name, version = excluded.version,
                   hash = excluded.hash, state = excluded.state, licence = excluded.licence,
                   publisher = excluded.publisher, detail = excluded.detail,
                   updated_at = excluded.updated_at""",
                (
                    extension_id,
                    kind,
                    name,
                    version,
                    digest,
                    state,
                    licence,
                    publisher,
                    json.dumps(detail or {}, ensure_ascii=False),
                    installed_at,
                    now,
                ),
            )
        return self.get_extension(extension_id) or {}

    def get_extension(self, extension_id: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM extensions WHERE extension_id = ?", (extension_id,)
        ).fetchone()
        if row is None:
            return None
        item = dict(row)
        try:
            item["detail"] = json.loads(item.get("detail") or "{}")
        except json.JSONDecodeError:
            item["detail"] = {}
        return item

    def list_extensions(self, kind: str | None = None) -> list[dict[str, Any]]:
        if kind:
            rows = self.conn.execute(
                "SELECT * FROM extensions WHERE kind = ? ORDER BY name", (kind,)
            ).fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM extensions ORDER BY kind, name").fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            try:
                item["detail"] = json.loads(item.get("detail") or "{}")
            except json.JSONDecodeError:
                item["detail"] = {}
            items.append(item)
        return items

    def delete_extension(self, extension_id: str) -> bool:
        with self.conn:
            cursor = self.conn.execute("DELETE FROM extensions WHERE extension_id = ?", (extension_id,))
        return cursor.rowcount > 0


    # ------------------------------------------------------------ thesis workspace
    def save_thesis_project(self, record: dict[str, Any]) -> dict[str, Any]:
        now = _now()
        project_id = str(record["project_id"])
        existing = self.get_thesis_project(project_id)
        template = json.dumps(record.get("template") or {}, sort_keys=True, ensure_ascii=False)
        if existing is None:
            self.conn.execute(
                "INSERT INTO thesis_projects (project_id, title, degree, discipline, school, language,"
                " template, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    project_id,
                    str(record.get("title") or ""),
                    str(record.get("degree") or "undergraduate"),
                    str(record.get("discipline") or ""),
                    str(record.get("school") or ""),
                    str(record.get("language") or "zh"),
                    template,
                    now,
                    now,
                ),
            )
        else:
            self.conn.execute(
                "UPDATE thesis_projects SET title=?, degree=?, discipline=?, school=?, language=?,"
                " template=?, updated_at=? WHERE project_id=?",
                (
                    str(record.get("title") or ""),
                    str(record.get("degree") or "undergraduate"),
                    str(record.get("discipline") or ""),
                    str(record.get("school") or ""),
                    str(record.get("language") or "zh"),
                    template,
                    now,
                    project_id,
                ),
            )
        self.conn.commit()
        saved = self.get_thesis_project(project_id)
        assert saved is not None
        return saved

    def get_thesis_project(self, project_id: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT project_id, title, degree, discipline, school, language, template, created_at, updated_at"
            " FROM thesis_projects WHERE project_id=?",
            (project_id,),
        ).fetchone()
        if row is None:
            return None
        item = dict(row)
        try:
            item["template"] = json.loads(item.get("template") or "{}")
        except json.JSONDecodeError:
            item["template"] = {}
        return item

    def list_thesis_projects(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT project_id, title, degree, school, updated_at FROM thesis_projects ORDER BY updated_at DESC"
        ).fetchall()
        return [dict(row) for row in rows]

    def save_thesis_chapter(
        self, project_id: str, chapter: dict[str, Any]
    ) -> dict[str, Any]:
        now = _now()
        self.conn.execute(
            "INSERT INTO thesis_chapters (project_id, chapter_id, title, body, order_index, version, updated_at)"
            " VALUES (?,?,?,?,?,?,?) ON CONFLICT(project_id, chapter_id) DO UPDATE SET"
            " title=excluded.title, body=excluded.body, order_index=excluded.order_index,"
            " version=excluded.version, updated_at=excluded.updated_at",
            (
                project_id,
                str(chapter["chapter_id"]),
                str(chapter.get("title") or ""),
                str(chapter.get("body") or ""),
                int(chapter.get("order_index") or 0),
                int(chapter.get("version") or 0),
                now,
            ),
        )
        self.conn.commit()
        return self.get_thesis_chapter(project_id, str(chapter["chapter_id"])) or {}

    def get_thesis_chapter(self, project_id: str, chapter_id: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT project_id, chapter_id, title, body, order_index, version, updated_at"
            " FROM thesis_chapters WHERE project_id=? AND chapter_id=?",
            (project_id, chapter_id),
        ).fetchone()
        return dict(row) if row else None

    def list_thesis_chapters(self, project_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT project_id, chapter_id, title, body, order_index, version, updated_at"
            " FROM thesis_chapters WHERE project_id=? ORDER BY order_index, chapter_id",
            (project_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    # ------------------------------------------------- thesis version history (RC17)
    def add_thesis_chapter_version(
        self,
        project_id: str,
        version_id: str,
        *,
        chapter_id: str,
        version: int,
        title: str = "",
        body: str = "",
        created_by: str = "",
    ) -> dict[str, Any]:
        """Append one immutable chapter version. Never updates an existing row."""
        now = _now()
        digest = hashlib.sha256((body or "").encode("utf-8")).hexdigest()
        self.conn.execute(
            "INSERT INTO thesis_chapter_versions"
            " (version_id, project_id, chapter_id, version, title, body, body_sha256,"
            "  created_at, created_by) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                version_id,
                project_id,
                chapter_id,
                int(version),
                title or "",
                body or "",
                digest,
                now,
                created_by,
            ),
        )
        self.conn.commit()
        return self.get_thesis_chapter_version(project_id, version_id)

    def get_thesis_chapter_version(self, project_id: str, version_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT version_id, project_id, chapter_id, version, title, body, body_sha256,"
            " created_at, created_by FROM thesis_chapter_versions"
            " WHERE project_id=? AND version_id=?",
            (project_id, version_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown thesis chapter version: {version_id}")
        return dict(row)

    def list_thesis_chapter_versions(
        self, project_id: str, chapter_id: str
    ) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT version_id, project_id, chapter_id, version, title, body_sha256,"
            " created_at, created_by FROM thesis_chapter_versions"
            " WHERE project_id=? AND chapter_id=? ORDER BY version, created_at",
            (project_id, chapter_id),
        ).fetchall()
        return [dict(row) for row in rows]

    # --------------------------------------------------- writing run records (RC17)
    def create_thesis_writing_run(
        self,
        project_id: str,
        run_id: str,
        *,
        chapter_id: str = "",
        kind: str = "chapter",
        mode: str = "",
        model: str = "",
        provider: str = "",
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int = 0,
        elapsed_ms: int = 0,
        saved: bool = False,
        output_text: str = "",
        created_by: str = "",
    ) -> dict[str, Any]:
        """Record one real model generation (append-only)."""
        now = _now()
        self.conn.execute(
            "INSERT INTO thesis_writing_runs"
            " (run_id, project_id, chapter_id, kind, mode, model, provider,"
            "  prompt_tokens, completion_tokens, total_tokens, elapsed_ms, saved,"
            "  output_sha256, created_at, created_by)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                run_id,
                project_id,
                chapter_id,
                kind,
                mode,
                model,
                provider,
                int(prompt_tokens),
                int(completion_tokens),
                int(total_tokens),
                int(elapsed_ms),
                1 if saved else 0,
                hashlib.sha256((output_text or "").encode("utf-8")).hexdigest(),
                now,
                created_by,
            ),
        )
        self.conn.commit()
        return self.get_thesis_writing_run(project_id, run_id)

    def get_thesis_writing_run(self, project_id: str, run_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM thesis_writing_runs WHERE project_id=? AND run_id=?",
            (project_id, run_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown thesis writing run: {run_id}")
        return dict(row)

    def list_thesis_writing_runs(
        self, project_id: str, *, chapter_id: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        if chapter_id:
            rows = self.conn.execute(
                "SELECT * FROM thesis_writing_runs WHERE project_id=? AND chapter_id=?"
                " ORDER BY created_at DESC, run_id LIMIT ?",
                (project_id, chapter_id, int(limit)),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM thesis_writing_runs WHERE project_id=?"
                " ORDER BY created_at DESC, run_id LIMIT ?",
                (project_id, int(limit)),
            ).fetchall()
        return [dict(row) for row in rows]

    # ---------------------------------------------------- quality gate runs (RC18)
    def add_quality_gate_run(
        self,
        project_id: str,
        run_id: str,
        *,
        paper_ref: str = "",
        verdict: str,
        reasons: list[dict[str, Any]],
        citation_summary: dict[str, Any],
        claim_summary: dict[str, Any],
        quality_run_id: str = "",
        created_by: str = "",
    ) -> dict[str, Any]:
        """Append one gate run. Existing runs are never modified."""
        self.conn.execute(
            "INSERT INTO quality_gate_runs"
            " (run_id, project_id, paper_ref, verdict, reasons_json, citation_summary_json,"
            "  claim_summary_json, quality_run_id, created_at, created_by)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                run_id,
                project_id,
                paper_ref,
                verdict,
                json.dumps(reasons, ensure_ascii=False, sort_keys=True),
                json.dumps(citation_summary, ensure_ascii=False, sort_keys=True),
                json.dumps(claim_summary, ensure_ascii=False, sort_keys=True),
                quality_run_id,
                _now(),
                created_by,
            ),
        )
        self.conn.commit()
        return self.get_quality_gate_run(project_id, run_id)

    def get_quality_gate_run(self, project_id: str, run_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM quality_gate_runs WHERE project_id=? AND run_id=?",
            (project_id, run_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown quality gate run: {run_id}")
        return self._quality_gate_row(dict(row))

    def list_quality_gate_runs(
        self, project_id: str, *, limit: int = 50
    ) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM quality_gate_runs WHERE project_id=?"
            " ORDER BY created_at DESC, run_id LIMIT ?",
            (project_id, int(limit)),
        ).fetchall()
        return [self._quality_gate_row(dict(row)) for row in rows]

    @staticmethod
    def _quality_gate_row(row: dict[str, Any]) -> dict[str, Any]:
        for key, field in (
            ("reasons", "reasons_json"),
            ("citationSummary", "citation_summary_json"),
            ("claimSummary", "claim_summary_json"),
        ):
            try:
                row[key] = json.loads(row.get(field) or "{}")
            except json.JSONDecodeError:
                row[key] = {} if key != "reasons" else []
            row.pop(field, None)
        return row

    # ------------------------------------------------ collaboration runs (RC19)
    def add_collab_run(
        self,
        project_id: str,
        run_id: str,
        *,
        paper_ref: str = "",
        reviewer_count: int = 0,
        task_count: int = 0,
        execution_mode: str = "deterministic",
        created_by: str = "",
    ) -> dict[str, Any]:
        """Open one collaboration run in the ``running`` state."""

        self.conn.execute(
            "INSERT INTO collab_runs"
            " (run_id, project_id, paper_ref, state, reviewer_count, task_count,"
            "  failed_tasks, total_tokens, estimated_cost_usd, execution_mode,"
            "  review_run_id, created_at, finished_at, created_by)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                run_id,
                project_id,
                paper_ref,
                "running",
                int(reviewer_count),
                int(task_count),
                0,
                0,
                0.0,
                execution_mode,
                "",
                _now(),
                "",
                created_by,
            ),
        )
        self.conn.commit()
        return self.get_collab_run(project_id, run_id)

    def finish_collab_run(
        self,
        project_id: str,
        run_id: str,
        *,
        state: str,
        failed_tasks: int = 0,
        total_tokens: int = 0,
        estimated_cost_usd: float = 0.0,
        review_run_id: str = "",
    ) -> dict[str, Any]:
        self.conn.execute(
            "UPDATE collab_runs SET state=?, failed_tasks=?, total_tokens=?,"
            " estimated_cost_usd=?, review_run_id=?, finished_at=?"
            " WHERE project_id=? AND run_id=?",
            (
                state,
                int(failed_tasks),
                int(total_tokens),
                float(estimated_cost_usd),
                review_run_id,
                _now(),
                project_id,
                run_id,
            ),
        )
        self.conn.commit()
        return self.get_collab_run(project_id, run_id)

    def get_collab_run(self, project_id: str, run_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM collab_runs WHERE project_id=? AND run_id=?",
            (project_id, run_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown collaboration run: {run_id}")
        return self._collab_run_row(dict(row))

    def list_collab_runs(
        self, project_id: str, *, limit: int = 50
    ) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM collab_runs WHERE project_id=?"
            " ORDER BY created_at DESC, run_id LIMIT ?",
            (project_id, int(limit)),
        ).fetchall()
        return [self._collab_run_row(dict(row)) for row in rows]

    def add_collab_task(
        self,
        project_id: str,
        task_id: str,
        run_id: str,
        *,
        agent_id: str = "",
        role: str = "",
    ) -> dict[str, Any]:
        self.conn.execute(
            "INSERT INTO collab_tasks"
            " (task_id, run_id, project_id, agent_id, role, state, attempts,"
            "  elapsed_ms, prompt_tokens, completion_tokens, total_tokens,"
            "  finding_count, error, started_at, finished_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                task_id,
                run_id,
                project_id,
                agent_id,
                role,
                "pending",
                0,
                0,
                0,
                0,
                0,
                0,
                "",
                "",
                "",
            ),
        )
        self.conn.commit()
        return self.get_collab_task(project_id, task_id)

    def update_collab_task(
        self,
        project_id: str,
        task_id: str,
        *,
        state: str,
        attempts: int = 0,
        elapsed_ms: int = 0,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int = 0,
        finding_count: int = 0,
        error: str = "",
        started_at: str = "",
        finished_at: str = "",
    ) -> dict[str, Any]:
        self.conn.execute(
            "UPDATE collab_tasks SET state=?, attempts=?, elapsed_ms=?,"
            " prompt_tokens=?, completion_tokens=?, total_tokens=?,"
            " finding_count=?, error=?, started_at=?, finished_at=?"
            " WHERE project_id=? AND task_id=?",
            (
                state,
                int(attempts),
                int(elapsed_ms),
                int(prompt_tokens),
                int(completion_tokens),
                int(total_tokens),
                int(finding_count),
                error,
                started_at,
                finished_at,
                project_id,
                task_id,
            ),
        )
        self.conn.commit()
        return self.get_collab_task(project_id, task_id)

    def get_collab_task(self, project_id: str, task_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM collab_tasks WHERE project_id=? AND task_id=?",
            (project_id, task_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown collaboration task: {task_id}")
        return self._collab_task_row(dict(row))

    def list_collab_tasks(
        self, project_id: str, run_id: str
    ) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM collab_tasks WHERE project_id=? AND run_id=?"
            " ORDER BY started_at, task_id",
            (project_id, run_id),
        ).fetchall()
        return [self._collab_task_row(dict(row)) for row in rows]

    @staticmethod
    def _collab_run_row(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "runId": row.get("run_id", ""),
            "projectId": row.get("project_id", ""),
            "paperRef": row.get("paper_ref", ""),
            "state": row.get("state", ""),
            "reviewerCount": int(row.get("reviewer_count") or 0),
            "taskCount": int(row.get("task_count") or 0),
            "failedTasks": int(row.get("failed_tasks") or 0),
            "totalTokens": int(row.get("total_tokens") or 0),
            "estimatedCostUsd": float(row.get("estimated_cost_usd") or 0.0),
            "executionMode": row.get("execution_mode", ""),
            "reviewRunId": row.get("review_run_id", ""),
            "createdAt": row.get("created_at", ""),
            "finishedAt": row.get("finished_at", ""),
            "createdBy": row.get("created_by", ""),
        }

    @staticmethod
    def _collab_task_row(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "taskId": row.get("task_id", ""),
            "runId": row.get("run_id", ""),
            "projectId": row.get("project_id", ""),
            "agentId": row.get("agent_id", ""),
            "role": row.get("role", ""),
            "state": row.get("state", ""),
            "attempts": int(row.get("attempts") or 0),
            "elapsedMs": int(row.get("elapsed_ms") or 0),
            "promptTokens": int(row.get("prompt_tokens") or 0),
            "completionTokens": int(row.get("completion_tokens") or 0),
            "totalTokens": int(row.get("total_tokens") or 0),
            "findingCount": int(row.get("finding_count") or 0),
            "error": row.get("error", ""),
            "startedAt": row.get("started_at", ""),
            "finishedAt": row.get("finished_at", ""),
        }

    # ------------------------------------------------ research loop runs (RC20)
    def add_research_loop_run(
        self,
        project_id: str,
        run_id: str,
        *,
        topic: str = "",
        paper_ref: str = "",
        step_count: int = 0,
        options: dict[str, Any] | None = None,
        created_by: str = "",
    ) -> dict[str, Any]:
        self.conn.execute(
            "INSERT INTO research_loop_runs"
            " (run_id, project_id, topic, paper_ref, state, step_count,"
            "  completed_steps, blocked_steps, failed_steps, options_json,"
            "  created_at, finished_at, created_by)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                run_id,
                project_id,
                topic,
                paper_ref,
                "running",
                int(step_count),
                0,
                0,
                0,
                json.dumps(options or {}, ensure_ascii=False, sort_keys=True),
                _now(),
                "",
                created_by,
            ),
        )
        self.conn.commit()
        return self.get_research_loop_run(project_id, run_id)

    def finish_research_loop_run(
        self,
        project_id: str,
        run_id: str,
        *,
        state: str,
        completed_steps: int,
        blocked_steps: int,
        failed_steps: int,
    ) -> dict[str, Any]:
        self.conn.execute(
            "UPDATE research_loop_runs SET state=?, completed_steps=?,"
            " blocked_steps=?, failed_steps=?, finished_at=?"
            " WHERE project_id=? AND run_id=?",
            (
                state,
                int(completed_steps),
                int(blocked_steps),
                int(failed_steps),
                _now(),
                project_id,
                run_id,
            ),
        )
        self.conn.commit()
        return self.get_research_loop_run(project_id, run_id)

    def get_research_loop_run(self, project_id: str, run_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM research_loop_runs WHERE project_id=? AND run_id=?",
            (project_id, run_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown research loop run: {run_id}")
        return self._research_loop_run_row(dict(row))

    def list_research_loop_runs(
        self, project_id: str, *, limit: int = 50
    ) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM research_loop_runs WHERE project_id=?"
            " ORDER BY created_at DESC, run_id LIMIT ?",
            (project_id, int(limit)),
        ).fetchall()
        return [self._research_loop_run_row(dict(row)) for row in rows]

    def add_research_loop_step(
        self,
        project_id: str,
        step_id: str,
        run_id: str,
        *,
        name: str,
        ordinal: int = 0,
    ) -> dict[str, Any]:
        self.conn.execute(
            "INSERT INTO research_loop_steps"
            " (step_id, run_id, project_id, name, ordinal, state, detail_json,"
            "  error, started_at, finished_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                step_id,
                run_id,
                project_id,
                name,
                int(ordinal),
                "pending",
                "{}",
                "",
                "",
                "",
            ),
        )
        self.conn.commit()
        return self.get_research_loop_step(project_id, step_id)

    def update_research_loop_step(
        self,
        project_id: str,
        step_id: str,
        *,
        state: str,
        detail: dict[str, Any] | None = None,
        error: str = "",
        started_at: str = "",
        finished_at: str = "",
    ) -> dict[str, Any]:
        self.conn.execute(
            "UPDATE research_loop_steps SET state=?, detail_json=?, error=?,"
            " started_at=?, finished_at=? WHERE project_id=? AND step_id=?",
            (
                state,
                json.dumps(detail or {}, ensure_ascii=False, sort_keys=True),
                error,
                started_at,
                finished_at,
                project_id,
                step_id,
            ),
        )
        self.conn.commit()
        return self.get_research_loop_step(project_id, step_id)

    def get_research_loop_step(self, project_id: str, step_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM research_loop_steps WHERE project_id=? AND step_id=?",
            (project_id, step_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown research loop step: {step_id}")
        return self._research_loop_step_row(dict(row))

    def list_research_loop_steps(
        self, project_id: str, run_id: str
    ) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM research_loop_steps WHERE project_id=? AND run_id=?"
            " ORDER BY ordinal, step_id",
            (project_id, run_id),
        ).fetchall()
        return [self._research_loop_step_row(dict(row)) for row in rows]

    @staticmethod
    def _research_loop_run_row(row: dict[str, Any]) -> dict[str, Any]:
        try:
            options = json.loads(row.get("options_json") or "{}")
        except json.JSONDecodeError:
            options = {}
        return {
            "runId": row.get("run_id", ""),
            "projectId": row.get("project_id", ""),
            "topic": row.get("topic", ""),
            "paperRef": row.get("paper_ref", ""),
            "state": row.get("state", ""),
            "stepCount": int(row.get("step_count") or 0),
            "completedSteps": int(row.get("completed_steps") or 0),
            "blockedSteps": int(row.get("blocked_steps") or 0),
            "failedSteps": int(row.get("failed_steps") or 0),
            "options": options,
            "createdAt": row.get("created_at", ""),
            "finishedAt": row.get("finished_at", ""),
            "createdBy": row.get("created_by", ""),
        }

    @staticmethod
    def _research_loop_step_row(row: dict[str, Any]) -> dict[str, Any]:
        try:
            detail = json.loads(row.get("detail_json") or "{}")
        except json.JSONDecodeError:
            detail = {}
        return {
            "stepId": row.get("step_id", ""),
            "runId": row.get("run_id", ""),
            "projectId": row.get("project_id", ""),
            "name": row.get("name", ""),
            "ordinal": int(row.get("ordinal") or 0),
            "state": row.get("state", ""),
            "detail": detail,
            "error": row.get("error", ""),
            "startedAt": row.get("started_at", ""),
            "finishedAt": row.get("finished_at", ""),
        }

    def save_thesis_document(self, project_id: str, kind: str, doc_id: str, body: Any) -> dict[str, Any]:
        now = _now()
        payload = json.dumps(body, sort_keys=True, ensure_ascii=False)
        existing = self.conn.execute(
            "SELECT 1 FROM thesis_documents WHERE project_id=? AND kind=? AND doc_id=?",
            (project_id, kind, doc_id),
        ).fetchone()
        if existing is not None and kind == "claim":
            # Claims are the migration source for the evidence graph: an
            # overwrite would silently change the evidence base the graph was
            # built from. Refuse to replace a claim document in place.
            raise StoreError(
                f"claim document {doc_id!r} already exists; refusing to overwrite"
            )
        self.conn.execute(
            "INSERT INTO thesis_documents (project_id, kind, doc_id, body, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?) ON CONFLICT(project_id, kind, doc_id) DO UPDATE SET"
            " body=excluded.body, updated_at=excluded.updated_at",
            (project_id, kind, doc_id, payload, now, now),
        )
        self.conn.commit()
        return {"projectId": project_id, "kind": kind, "docId": doc_id, "body": body, "updatedAt": now}

    def list_thesis_documents(self, project_id: str, kind: str | None = None) -> list[dict[str, Any]]:
        if kind is None:
            rows = self.conn.execute(
                "SELECT project_id, kind, doc_id, body, updated_at FROM thesis_documents"
                " WHERE project_id=? ORDER BY updated_at",
                (project_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT project_id, kind, doc_id, body, updated_at FROM thesis_documents"
                " WHERE project_id=? AND kind=? ORDER BY updated_at",
                (project_id, kind),
            ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            try:
                item["body"] = json.loads(item.get("body") or "{}")
            except json.JSONDecodeError:
                item["body"] = {}
            items.append(item)
        return items

    def delete_thesis_document(self, project_id: str, kind: str, doc_id: str) -> bool:
        cursor = self.conn.execute(
            "DELETE FROM thesis_documents WHERE project_id=? AND kind=? AND doc_id=?",
            (project_id, kind, doc_id),
        )
        self.conn.commit()
        return cursor.rowcount > 0


    # ------------------------------------------------------------ conversations
    def add_conversation(self, title: str = "New conversation", project_id: str = "", kind: str = "general") -> dict[str, Any]:
        conversation_id = f"conv_{uuid.uuid4().hex[:12]}"
        now = _now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO conversations (conversation_id, project_id, title, kind, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (conversation_id, project_id, title[:200], kind, now, now),
            )
        return self.get_conversation(conversation_id)

    def get_conversation(self, conversation_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT conversation_id, project_id, title, kind, created_at, updated_at "
            "FROM conversations WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown conversation {conversation_id}")
        return dict(row)

    def list_conversations(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT conversation_id, project_id, title, kind, created_at, updated_at "
            "FROM conversations ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def update_conversation(self, conversation_id: str, title: str | None = None, project_id: str | None = None) -> dict[str, Any]:
        fields: dict[str, Any] = {}
        if title is not None:
            fields["title"] = title[:200]
        if project_id is not None:
            fields["project_id"] = project_id
        assignments = ", ".join(f"{k} = ?" for k in fields)
        if assignments:
            assignments += ", "
        assignments += "updated_at = ?"
        with self.conn:
            self.conn.execute(
                f"UPDATE conversations SET {assignments} WHERE conversation_id = ?",
                list(fields.values()) + [_now(), conversation_id],
            )
        return self.get_conversation(conversation_id)

    def delete_conversation(self, conversation_id: str) -> bool:
        cursor = self.conn.execute("DELETE FROM conversations WHERE conversation_id = ?", (conversation_id,))
        self.conn.commit()
        return cursor.rowcount > 0

    def add_conversation_message(self, conversation_id: str, role: str, content: str, meta: Any = None) -> dict[str, Any]:
        message_id = f"msg_{uuid.uuid4().hex[:12]}"
        now = _now()
        payload = json.dumps(meta or {}, ensure_ascii=False)
        with self.conn:
            self.conn.execute(
                "INSERT INTO conversation_messages (message_id, conversation_id, role, content, meta, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (message_id, conversation_id, role, content, payload, now),
            )
            self.conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE conversation_id = ?",
                (now, conversation_id),
            )
        return self.get_conversation_message(message_id)

    def get_conversation_message(self, message_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT message_id, conversation_id, role, content, meta, created_at "
            "FROM conversation_messages WHERE message_id = ?",
            (message_id,),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown message {message_id}")
        return dict(row)

    def list_conversation_messages(self, conversation_id: str, limit: int = 500) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT message_id, conversation_id, role, content, meta, created_at "
            "FROM conversation_messages WHERE conversation_id = ? ORDER BY created_at ASC, rowid ASC LIMIT ?",
            (conversation_id, limit),
        ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            try:
                item["meta"] = json.loads(item["meta"])
            except json.JSONDecodeError:
                item["meta"] = {}
            out.append(item)
        return out

    def describe(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "schema_version": self.schema_version,
            "projects": self.conn.execute("SELECT COUNT(*) AS c FROM projects").fetchone()["c"],
            "tasks": self.conn.execute("SELECT COUNT(*) AS c FROM tasks").fetchone()["c"],
            "events": self.conn.execute("SELECT COUNT(*) AS c FROM events").fetchone()["c"],
            "artifacts": self.conn.execute("SELECT COUNT(*) AS c FROM artifacts").fetchone()["c"],
            "approvals": self.conn.execute("SELECT COUNT(*) AS c FROM approvals").fetchone()["c"],
        }

    def close(self) -> None:
        """Close every connection this store opened (any thread)."""
        with self._lock:
            connections = list(self._connections)
            self._connections.clear()
        for conn in connections:
            try:
                conn.commit()
                conn.close()
            except sqlite3.Error:
                continue
        self._local = threading.local()
