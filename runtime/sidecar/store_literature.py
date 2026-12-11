"""Part of the SQLite store: methods moved out of `Store` verbatim.

The mixin carries no state of its own; it reaches the connection through the
`Store` instance it is mixed into.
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


class StoreLiteratureMixin:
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

