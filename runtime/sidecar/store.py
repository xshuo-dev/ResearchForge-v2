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


class Store(WorkbenchStore):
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
