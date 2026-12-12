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
class StoreEventsMixin:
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
                _log.debug("suppressed exception at %s:%d: %s", __name__, 732, sys.exc_info()[1])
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
