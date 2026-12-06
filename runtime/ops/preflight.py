"""Pre-migration dirty-data preflight for the v23 durable event log.

The v23 migration arms immutability triggers and makes ``(task_id, seq)``
unique.  A database that already holds rows violating those rules cannot be
chained unambiguously, so the migration must not be attempted blindly.

This module is strictly **read-only**: it opens the database with ``mode=ro``
so it cannot create, update or delete anything, and it never calls
``Store.migrate``.  It reports anomalies and, when the database is clean,
produces a pre-migration snapshot (object counts, row counts, file SHA256)
that the migration report can cite.

The scan is **schema-aware**.  A genuine mainline v22 database does not yet
have the durable columns or tables (they are introduced by v23), while a
database that previously carried the sideline durable schema does.  Both
shapes are handled: each check runs only against structures that exist, and the
snapshot records which durable structures are present.

Anomalies are never repaired here.  Remediation is an operator decision.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from runtime.sidecar.store import Store

EFFECT_STATUSES = {"pending", "succeeded", "failed", "unknown", "committed", "aborted"}


@dataclass
class Finding:
    """One anomaly, with enough context to locate and decide on it."""

    check: str
    detail: str
    count: int = 1
    examples: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "check": self.check,
            "detail": self.detail,
            "count": self.count,
            "examples": self.examples[:10],
        }


class PrelightError(RuntimeError):
    """Raised when the database cannot be scanned at all (not an anomaly)."""


def _ro(db_path: Path) -> sqlite3.Connection:
    """Open a database that can only be read."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class DurablePreflight:
    """Read-only scan of a database before the v23 durable migration."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        if not self.db_path.exists():
            raise PrelightError(f"database not found: {self.db_path}")
        self.conn = _ro(self.db_path)
        self.findings: list[Finding] = []

    # ------------------------------------------------------------------ helpers

    def _tables(self) -> list[str]:
        rows = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        return [r["name"] for r in rows]

    def _columns(self, table: str) -> list[str]:
        return [c[1] for c in self.conn.execute(f"PRAGMA table_info({table})")]

    def _exists(self, table: str) -> bool:
        return table in self._tables()

    def _has_column(self, table: str, column: str) -> bool:
        if not self._exists(table):
            return False
        return column in self._columns(table)

    def _scalar(self, sql: str, params: tuple[Any, ...] = ()) -> Any:
        row = self.conn.execute(sql, params).fetchone()
        return row[0] if row else None

    def _rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    def _add(self, check: str, detail: str, rows: list[Any], key) -> None:
        if not rows:
            return
        self.findings.append(
            Finding(
                check=check,
                detail=detail,
                count=len(rows),
                examples=[key(r) for r in rows[:10]],
            )
        )

    # ---------------------------------------------------------------------- checks

    def check_duplicate_task_seq(self) -> None:
        """Duplicate ``(task_id, seq)`` rows cannot be chained uniquely."""
        rows = self._rows(
            "SELECT task_id, seq, COUNT(*) AS n FROM events "
            "GROUP BY task_id, seq HAVING n > 1 ORDER BY task_id, seq LIMIT 200"
        )
        self._add(
            "duplicate_task_seq",
            "events has duplicate (task_id, seq) rows; the v23 unique index "
            "and the hash chain cannot be applied unambiguously",
            rows,
            lambda r: f"task={r['task_id']} seq={r['seq']} n={r['n']}",
        )

    def check_empty_event_ids(self) -> None:
        """``event_id`` is the chain anchor; an empty value is an anomaly."""
        if not self._has_column("events", "event_id"):
            return
        rows = self._rows(
            "SELECT rowid, task_id, seq FROM events "
            "WHERE event_id IS NULL OR TRIM(event_id) = '' LIMIT 200"
        )
        self._add(
            "empty_event_id",
            "events has rows with an empty or NULL event_id",
            rows,
            lambda r: f"rowid={r['rowid']} task={r['task_id']} seq={r['seq']}",
        )

    def check_illegal_event_seq(self) -> None:
        """Sequence numbers must be integers >= 1."""
        rows = self._rows(
            "SELECT rowid, task_id, seq FROM events "
            "WHERE seq IS NULL OR seq < 1 LIMIT 200"
        )
        self._add(
            "illegal_event_seq",
            "events has rows whose seq is NULL or less than 1",
            rows,
            lambda r: f"rowid={r['rowid']} task={r['task_id']} seq={r['seq']!r}",
        )

    def check_event_seq_gaps(self) -> None:
        """A gap in a task's sequence leaves the tail ambiguous."""
        rows = self._rows(
            "SELECT e.task_id, e.seq, m.max_seq FROM events e "
            "JOIN (SELECT task_id, MAX(seq) AS max_seq FROM events "
            "GROUP BY task_id) m ON m.task_id = e.task_id "
            " WHERE e.seq < m.max_seq AND NOT EXISTS ("
            "   SELECT 1 FROM events g WHERE g.task_id = e.task_id AND g.seq = e.seq + 1) "
            " ORDER BY e.task_id, e.seq LIMIT 200"
        )
        self._add(
            "event_seq_gap",
            "events has a missing sequence number inside a task's log",
            rows,
            lambda r: f"task={r['task_id']} seq={r['seq']} max={r['max_seq']}",
        )

    def check_event_hash_chain(self) -> None:
        """Recompute the chain exactly as ``_backfill_event_chain`` would."""
        if not (
            self._has_column("events", "event_id")
            and self._has_column("events", "content_hash")
        ):
            return
        rows = self._rows(
            "SELECT rowid AS rid, task_id, run_id, seq, at, type, payload, "
            "raw_event_type, event_id, prev_hash, content_hash "
            "FROM events ORDER BY task_id, seq, rowid"
        )
        current_task = ""
        prev_hash = ""
        mismatched: list[Any] = []
        for row in rows:
            task_id = str(row["task_id"])
            if task_id != current_task:
                current_task = task_id
                prev_hash = ""
            seq = int(row["seq"])
            event_id = str(row["event_id"] or "")
            payload_json = Store._canonical_payload_json(row["payload"])
            content_hash = Store.event_content_hash(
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
                mismatched.append(row)
            prev_hash = content_hash
        self._add(
            "event_hash_mismatch",
            "events rows whose event_id/prev_hash/content_hash do not match the "
            "recomputed chain",
            mismatched,
            lambda r: f"rowid={r['rid']} task={r['task_id']} seq={r['seq']}",
        )

    def check_checkpoint_references(self) -> None:
        """Checkpoint rows must point at a real task, a real event and a valid digest."""
        if not self._exists("task_checkpoints"):
            return
        broken_task: list[Any] = []
        for row in self._rows("SELECT checkpoint_id, task_id FROM task_checkpoints"):
            if not self._scalar("SELECT 1 FROM tasks WHERE task_id = ?", (row["task_id"],)):
                broken_task.append(row)
        self._add(
            "checkpoint_unknown_task",
            "task_checkpoints references a task_id that is not present in tasks",
            broken_task,
            lambda r: f"checkpoint={r['checkpoint_id']} task={r['task_id']}",
        )

        if self._has_column("task_checkpoints", "event_seq"):
            broken_seq: list[Any] = []
            for row in self._rows(
                "SELECT checkpoint_id, task_id, event_seq FROM task_checkpoints"
            ):
                seq = row["event_seq"]
                if seq is None:
                    continue
                exists = self._scalar(
                    "SELECT 1 FROM events WHERE task_id = ? AND seq = ?",
                    (row["task_id"], seq),
                )
                if not exists:
                    broken_seq.append(row)
            self._add(
                "checkpoint_broken_event_seq",
                "task_checkpoints.event_seq does not resolve to an event row",
                broken_seq,
                lambda r: f"checkpoint={r['checkpoint_id']} task={r['task_id']} "
                f"event_seq={r['event_seq']}",
            )

        if self._has_column("task_checkpoints", "sha256"):
            tampered: list[Any] = []
            for row in self._rows(
                "SELECT checkpoint_id, task_id, payload, sha256 FROM task_checkpoints "
                "WHERE valid = 1"
            ):
                recomputed = hashlib.sha256((row["payload"] or "").encode("utf-8")).hexdigest()
                if (row["sha256"] or "") != recomputed:
                    tampered.append(row)
            self._add(
                "checkpoint_digest_mismatch",
                "a valid checkpoint whose stored sha256 does not match its payload",
                tampered,
                lambda r: f"checkpoint={r['checkpoint_id']} task={r['task_id']}",
            )

    def check_external_effects(self) -> None:
        """External-effect rows must be internally consistent."""
        if not self._exists("external_effects"):
            return
        bad_status: list[Any] = []
        for row in self._rows("SELECT effect_id, status FROM external_effects"):
            if row["status"] not in EFFECT_STATUSES:
                bad_status.append(row)
        self._add(
            "effect_invalid_status",
            "external_effects holds a status outside the known set",
            bad_status,
            lambda r: f"effect={r['effect_id']} status={r['status']!r}",
        )

        if self._has_column("external_effects", "invocation_id"):
            dangling: list[Any] = []
            for row in self._rows(
                "SELECT effect_id, invocation_id FROM external_effects "
                "WHERE invocation_id IS NOT NULL AND invocation_id <> ''"
            ):
                if not self._scalar(
                    "SELECT 1 FROM tool_invocations WHERE invocation_id = ?",
                    (row["invocation_id"],),
                ):
                    dangling.append(row)
            self._add(
                "effect_dangling_invocation",
                "external_effects references an invocation_id with no "
                "tool_invocations row",
                dangling,
                lambda r: f"effect={r['effect_id']} invocation={r['invocation_id']}",
            )

        unknown_unreconciled: list[Any] = []
        for row in self._rows(
            "SELECT effect_id, status, evidence FROM external_effects WHERE status = 'unknown'"
        ):
            if not (row["evidence"] or "").strip():
                unknown_unreconciled.append(row)
        self._add(
            "effect_unknown_without_evidence",
            "an 'unknown' effect with no reconciliation evidence cannot be "
            "reconciled safely and must not be replayed",
            unknown_unreconciled,
            lambda r: f"effect={r['effect_id']}",
        )

        if self._has_column("external_effects", "reconciled_at"):
            resolved_untimestamped: list[Any] = []
            for row in self._rows(
                "SELECT effect_id, status, reconciled_at FROM external_effects "
                "WHERE status NOT IN ('unknown', 'pending')"
            ):
                if not (row["reconciled_at"] or "").strip():
                    resolved_untimestamped.append(row)
            self._add(
                "effect_resolved_without_reconciliation_time",
                "a resolved effect with no reconciled_at timestamp cannot be audited",
                resolved_untimestamped,
                lambda r: f"effect={r['effect_id']} status={r['status']}",
            )

    # --------------------------------------------------------------------- scan

    def run(self) -> list[Finding]:
        """Execute every check and return the findings."""
        try:
            self.check_duplicate_task_seq()
            self.check_empty_event_ids()
            self.check_illegal_event_seq()
            self.check_event_seq_gaps()
            self.check_event_hash_chain()
            self.check_checkpoint_references()
            self.check_external_effects()
        except sqlite3.DatabaseError as exc:
            raise PrelightError(f"scan failed: {exc}") from exc
        finally:
            self.conn.close()
        return self.findings

    # ------------------------------------------------------------------- snapshot

    def snapshot(self) -> dict[str, Any]:
        """Object/row inventory plus the file digest, for the migration report."""
        conn = _ro(self.db_path)
        try:
            tables = [
                r["name"]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' "
                    "AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
            indexes = [
                r["name"]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'index' "
                    "AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
            triggers = [
                r["name"]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'trigger' ORDER BY name"
                )
            ]
            schema_row = conn.execute(
                "SELECT MAX(version) AS v FROM schema_migrations"
            ).fetchone()
            row_counts = {
                t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables
            }
        finally:
            conn.close()

        schema_version = int(schema_row["v"]) if schema_row and schema_row["v"] else None
        durable_tables = [t for t in tables if t in DURABLE_TABLES]
        return {
            "database": str(self.db_path),
            "sha256": _sha256_file(self.db_path),
            "size_bytes": self.db_path.stat().st_size,
            "schema_version": schema_version,
            "tables": tables,
            "indexes": indexes,
            "triggers": triggers,
            "row_counts": row_counts,
            "durable_tables_present": durable_tables,
            "durable_columns_present": {
                table: self._columns(table) for table in DURABLE_TABLES
            },
        }

    def snapshot_to(self, path: Path) -> dict[str, Any]:
        """Write the snapshot as JSON and return it."""
        data = self.snapshot()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False),
            encoding="utf-8",
        )
        return data


DURABLE_TABLES = (
    "task_checkpoints",
    "tool_invocations",
    "external_effects",
    "event_heads",
)


def preflight_database(db_path: Path) -> dict[str, Any]:
    """Scan ``db_path`` and return a report dict. Never writes to the database."""
    scanner = DurablePreflight(db_path)
    findings = scanner.run()
    return {
        "database": str(db_path),
        "clean": not findings,
        "finding_count": len(findings),
        "findings": [f.to_dict() for f in findings],
    }
