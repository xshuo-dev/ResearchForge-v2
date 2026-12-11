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
from .store_admin import StoreAdminMixin
from .store_projects import StoreProjectsMixin
from .store_literature import StoreLiteratureMixin
from .store_research import StoreResearchMixin
from .store_execution import StoreExecutionMixin
from .store_events import StoreEventsMixin


class Store(StoreAdminMixin, StoreProjectsMixin, StoreLiteratureMixin, StoreResearchMixin, StoreExecutionMixin, StoreEventsMixin, WorkbenchStore):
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