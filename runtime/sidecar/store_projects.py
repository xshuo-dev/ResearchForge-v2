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


class StoreProjectsMixin:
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
