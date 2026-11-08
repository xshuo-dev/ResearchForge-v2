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
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterable

SCHEMA = "rf.task.event.v1"

SCHEMA_VERSION = 5


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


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
        conn = self._connect()
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        conn.commit()
        self.migrate()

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
                for stmt in MIGRATIONS[step]["up"]:
                    self.conn.execute(stmt)
                self.conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (step, _now()),
                )
            current = step
        while current > target:
            step = current
            with self.conn:
                for stmt in MIGRATIONS[step]["down"]:
                    self.conn.execute(stmt)
                self.conn.execute("DELETE FROM schema_migrations WHERE version = ?", (step,))
            current = step - 1
        return current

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

    def integrity(self) -> list[str]:
        rows = self.conn.execute("PRAGMA integrity_check").fetchall()
        return [str(r[0]) for r in rows]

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
    def add_project(self, name: str, root: str) -> dict[str, Any]:
        project_id = f"prj_{uuid.uuid4().hex[:12]}"
        now = _now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO projects (project_id, name, root, archived, created_at, updated_at) "
                "VALUES (?, ?, ?, 0, ?, ?)",
                (project_id, name, root, now, now),
            )
        return self.get_project(project_id)

    def get_project(self, project_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT project_id, name, root, archived, created_at, updated_at "
            "FROM projects WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown project {project_id}")
        return dict(row)

    def list_projects(self, include_archived: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT project_id, name, root, archived, created_at, updated_at FROM projects"
        if not include_archived:
            sql += " WHERE archived = 0"
        sql += " ORDER BY created_at ASC"
        return [dict(r) for r in self.conn.execute(sql).fetchall()]

    def set_project_archived(self, project_id: str, archived: bool) -> dict[str, Any]:
        with self.conn:
            self.conn.execute(
                "UPDATE projects SET archived = ?, updated_at = ? WHERE project_id = ?",
                (1 if archived else 0, _now(), project_id),
            )
        return self.get_project(project_id)

    # ----------------------------------------------------------------- tasks
    def add_task(self, project_id: str, title: str, kind: str = "local-exec") -> dict[str, Any]:
        task_id = f"task_{uuid.uuid4().hex[:12]}"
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
        self, task_id: str, state: str, *, cancel_reason: str | None = None, error: str | None = None
    ) -> dict[str, Any]:
        with self.conn:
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

    # ---------------------------------------------------------------- events
    def append_events(self, events: Iterable[dict[str, Any]]) -> int:
        """Insert events, allocating a gapless seq per task when none is given.

        Concurrency-safe: the allocation and the insert happen in one
        ``BEGIN IMMEDIATE`` transaction, so two threads can never hand out the
        same seq for the same task.
        """
        items = list(events)
        if not items:
            return 0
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
                        ev.get("run_id", ""),
                        seq,
                        ev.get("at") or _now(),
                        ev["type"],
                        json.dumps(payload, ensure_ascii=False),
                        ev.get("raw_event_type"),
                    )
                )
            self.conn.executemany(
                "INSERT OR REPLACE INTO events (task_id, run_id, seq, at, type, payload, raw_event_type) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        return len(rows)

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
        current = self.get_approval(approval_id)
        if current["decision"] != "pending":
            # Idempotent: a second click must not flip a decided approval.
            return current
        with self.conn:
            self.conn.execute(
                "UPDATE approvals SET decision = ?, decided_at = ?, note = ? WHERE approval_id = ?",
                (decision, _now(), note, approval_id),
            )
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


    def recover_interrupted(self) -> list[str]:
        """Runs left in a live state by a crash become interrupted, not complete.

        The process that owned them is gone, so there is no evidence the work
        finished; the honest state is "interrupted" and it is recoverable.
        """
        rows = [
            dict(r)
            for r in self.conn.execute(
                "SELECT run_id, task_id FROM runs WHERE state IN ('queued', 'running', 'waiting_approval')"
            )
        ]
        for row in rows:
            self.update_run(row["run_id"], state="interrupted", finished_at=_now())
            if self.get_task(row["task_id"])["state"] in ("queued", "running", "waiting_approval"):
                self.set_task_state(row["task_id"], "interrupted")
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
        self.conn.commit()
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
        cursor = self.conn.execute("DELETE FROM extensions WHERE extension_id = ?", (extension_id,))
        self.conn.commit()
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

    def save_thesis_document(self, project_id: str, kind: str, doc_id: str, body: Any) -> dict[str, Any]:
        now = _now()
        payload = json.dumps(body, sort_keys=True, ensure_ascii=False)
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
