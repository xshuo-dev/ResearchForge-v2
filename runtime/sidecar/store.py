"""SQLite storage for the ResearchForge local sidecar.

Why SQLite here and not in the Tauri shell: the supervisor (P1) is Python, and the
history/audit rows are the supervisor's data. Keeping one writer avoids two sources
of truth. The Rust shell only reads through the sidecar's HTTP API.

The database lives under `RF_STATE_DIR` (or the app data dir) and is created with a
versioned migration table, so P1 can add tables without guessing at file layout.
"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = 1

MIGRATIONS: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS run_history (
        run_id      TEXT PRIMARY KEY,
        title       TEXT NOT NULL,
        opened_at   INTEGER NOT NULL,
        open_count  INTEGER NOT NULL DEFAULT 1,
        records     INTEGER NOT NULL DEFAULT 0,
        state       TEXT NOT NULL DEFAULT 'unknown'
    );
    CREATE TABLE IF NOT EXISTS audit (
        id      INTEGER PRIMARY KEY AUTOINCREMENT,
        at      INTEGER NOT NULL,
        action  TEXT NOT NULL,
        detail  TEXT NOT NULL DEFAULT ''
    );
    """,
]


class Store:
    """Tiny data layer: open once, migrate, then serve small queries."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self._migrate()

    def _migrate(self) -> None:
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at INTEGER NOT NULL)"
        )
        applied = {row[0] for row in self.conn.execute("SELECT version FROM schema_migrations")}
        for version, script in enumerate(MIGRATIONS, start=1):
            if version in applied:
                continue
            self.conn.executescript(script)
            self.conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (version, int(time.time() * 1000)),
            )
            self.conn.commit()

    # -- history ---------------------------------------------------------
    def history(self) -> dict[str, Any]:
        rows = self.conn.execute(
            "SELECT run_id, title, opened_at, open_count, records, state"
            " FROM run_history ORDER BY opened_at DESC LIMIT 50"
        ).fetchall()
        return {
            "version": 1,
            "entries": [
                {
                    "runId": row["run_id"],
                    "title": row["title"],
                    "openedAt": row["opened_at"],
                    "openCount": row["open_count"],
                    "records": row["records"],
                    "state": row["state"],
                }
                for row in rows
            ],
        }

    def record_open(self, run_id: str, title: str, records: int, state: str) -> dict[str, Any]:
        now = int(time.time() * 1000)
        self.conn.execute(
            """
            INSERT INTO run_history (run_id, title, opened_at, open_count, records, state)
            VALUES (?, ?, ?, 1, ?, ?)
            ON CONFLICT(run_id) DO UPDATE SET
                opened_at = excluded.opened_at,
                open_count = run_history.open_count + 1,
                records = excluded.records,
                state = excluded.state
            """,
            (run_id, title, now, records, state),
        )
        self.conn.commit()
        return self.history()

    def clear_history(self) -> dict[str, Any]:
        self.conn.execute("DELETE FROM run_history")
        self.conn.commit()
        return self.history()

    # -- audit -----------------------------------------------------------
    def audit(self, action: str, detail: str = "") -> None:
        self.conn.execute(
            "INSERT INTO audit (at, action, detail) VALUES (?, ?, ?)",
            (int(time.time() * 1000), action, detail[:2000]),
        )
        self.conn.commit()

    def audit_tail(self, limit: int = 40) -> list[dict[str, Any]]:
        rows: Iterable[sqlite3.Row] = self.conn.execute(
            "SELECT id, at, action, detail FROM audit ORDER BY id DESC LIMIT ?", (limit,)
        )
        return [
            {"id": row["id"], "at": row["at"], "action": row["action"], "detail": row["detail"]}
            for row in rows
        ]

    def close(self) -> None:
        try:
            self.conn.close()
        except sqlite3.Error:
            pass
