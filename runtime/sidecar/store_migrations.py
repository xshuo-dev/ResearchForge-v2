"""SQL migrations for the sidecar store.

Kept in its own module because the table is ~1,600 lines of DDL and has nothing to do
with how ``Store`` executes it: the class walks ``MIGRATIONS`` in order, applies ``up``
and rolls back with ``down``. Splitting it keeps ``store.py`` about behaviour.
"""

from __future__ import annotations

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
