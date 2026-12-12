"""Part of the SQLite store: methods moved out of `Store` verbatim.

The mixin carries no state of its own; it reaches the connection through the
`Store` instance it is mixed into.
"""

from __future__ import annotations
import logging
import sys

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



_log = logging.getLogger(__name__)
class StoreAdminMixin:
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
            _log.debug("suppressed exception at %s:%d: %s", __name__, 98, sys.exc_info()[1])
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

