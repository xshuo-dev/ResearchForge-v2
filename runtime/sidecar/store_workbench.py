"""Workbench rows: thesis projects, chapters, quality gates, collaboration runs,
research-loop runs, and conversations.

Split out of ``store.py`` because these are ~870 lines of uniform JSON-column CRUD that
share no SQL with the task/event engine. ``Store`` inherits this mixin, so every caller
keeps using the same object and the same method names.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from .store_support import StoreError, _now


class WorkbenchStore:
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

    # ------------------------------------------------- thesis version history (RC17)
    def add_thesis_chapter_version(
        self,
        project_id: str,
        version_id: str,
        *,
        chapter_id: str,
        version: int,
        title: str = "",
        body: str = "",
        created_by: str = "",
    ) -> dict[str, Any]:
        """Append one immutable chapter version. Never updates an existing row."""
        now = _now()
        digest = hashlib.sha256((body or "").encode("utf-8")).hexdigest()
        self.conn.execute(
            "INSERT INTO thesis_chapter_versions"
            " (version_id, project_id, chapter_id, version, title, body, body_sha256,"
            "  created_at, created_by) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                version_id,
                project_id,
                chapter_id,
                int(version),
                title or "",
                body or "",
                digest,
                now,
                created_by,
            ),
        )
        self.conn.commit()
        return self.get_thesis_chapter_version(project_id, version_id)

    def get_thesis_chapter_version(self, project_id: str, version_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT version_id, project_id, chapter_id, version, title, body, body_sha256,"
            " created_at, created_by FROM thesis_chapter_versions"
            " WHERE project_id=? AND version_id=?",
            (project_id, version_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown thesis chapter version: {version_id}")
        return dict(row)

    def list_thesis_chapter_versions(
        self, project_id: str, chapter_id: str
    ) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT version_id, project_id, chapter_id, version, title, body_sha256,"
            " created_at, created_by FROM thesis_chapter_versions"
            " WHERE project_id=? AND chapter_id=? ORDER BY version, created_at",
            (project_id, chapter_id),
        ).fetchall()
        return [dict(row) for row in rows]

    # --------------------------------------------------- writing run records (RC17)
    def create_thesis_writing_run(
        self,
        project_id: str,
        run_id: str,
        *,
        chapter_id: str = "",
        kind: str = "chapter",
        mode: str = "",
        model: str = "",
        provider: str = "",
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int = 0,
        elapsed_ms: int = 0,
        saved: bool = False,
        output_text: str = "",
        created_by: str = "",
    ) -> dict[str, Any]:
        """Record one real model generation (append-only)."""
        now = _now()
        self.conn.execute(
            "INSERT INTO thesis_writing_runs"
            " (run_id, project_id, chapter_id, kind, mode, model, provider,"
            "  prompt_tokens, completion_tokens, total_tokens, elapsed_ms, saved,"
            "  output_sha256, created_at, created_by)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                run_id,
                project_id,
                chapter_id,
                kind,
                mode,
                model,
                provider,
                int(prompt_tokens),
                int(completion_tokens),
                int(total_tokens),
                int(elapsed_ms),
                1 if saved else 0,
                hashlib.sha256((output_text or "").encode("utf-8")).hexdigest(),
                now,
                created_by,
            ),
        )
        self.conn.commit()
        return self.get_thesis_writing_run(project_id, run_id)

    def get_thesis_writing_run(self, project_id: str, run_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM thesis_writing_runs WHERE project_id=? AND run_id=?",
            (project_id, run_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown thesis writing run: {run_id}")
        return dict(row)

    def list_thesis_writing_runs(
        self, project_id: str, *, chapter_id: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        if chapter_id:
            rows = self.conn.execute(
                "SELECT * FROM thesis_writing_runs WHERE project_id=? AND chapter_id=?"
                " ORDER BY created_at DESC, run_id LIMIT ?",
                (project_id, chapter_id, int(limit)),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM thesis_writing_runs WHERE project_id=?"
                " ORDER BY created_at DESC, run_id LIMIT ?",
                (project_id, int(limit)),
            ).fetchall()
        return [dict(row) for row in rows]

    # ---------------------------------------------------- quality gate runs (RC18)
    def add_quality_gate_run(
        self,
        project_id: str,
        run_id: str,
        *,
        paper_ref: str = "",
        verdict: str,
        reasons: list[dict[str, Any]],
        citation_summary: dict[str, Any],
        claim_summary: dict[str, Any],
        quality_run_id: str = "",
        created_by: str = "",
    ) -> dict[str, Any]:
        """Append one gate run. Existing runs are never modified."""
        self.conn.execute(
            "INSERT INTO quality_gate_runs"
            " (run_id, project_id, paper_ref, verdict, reasons_json, citation_summary_json,"
            "  claim_summary_json, quality_run_id, created_at, created_by)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                run_id,
                project_id,
                paper_ref,
                verdict,
                json.dumps(reasons, ensure_ascii=False, sort_keys=True),
                json.dumps(citation_summary, ensure_ascii=False, sort_keys=True),
                json.dumps(claim_summary, ensure_ascii=False, sort_keys=True),
                quality_run_id,
                _now(),
                created_by,
            ),
        )
        self.conn.commit()
        return self.get_quality_gate_run(project_id, run_id)

    def get_quality_gate_run(self, project_id: str, run_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM quality_gate_runs WHERE project_id=? AND run_id=?",
            (project_id, run_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown quality gate run: {run_id}")
        return self._quality_gate_row(dict(row))

    def list_quality_gate_runs(
        self, project_id: str, *, limit: int = 50
    ) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM quality_gate_runs WHERE project_id=?"
            " ORDER BY created_at DESC, run_id LIMIT ?",
            (project_id, int(limit)),
        ).fetchall()
        return [self._quality_gate_row(dict(row)) for row in rows]

    @staticmethod
    def _quality_gate_row(row: dict[str, Any]) -> dict[str, Any]:
        for key, field in (
            ("reasons", "reasons_json"),
            ("citationSummary", "citation_summary_json"),
            ("claimSummary", "claim_summary_json"),
        ):
            try:
                row[key] = json.loads(row.get(field) or "{}")
            except json.JSONDecodeError:
                row[key] = {} if key != "reasons" else []
            row.pop(field, None)
        return row

    # ------------------------------------------------ collaboration runs (RC19)
    def add_collab_run(
        self,
        project_id: str,
        run_id: str,
        *,
        paper_ref: str = "",
        reviewer_count: int = 0,
        task_count: int = 0,
        execution_mode: str = "deterministic",
        created_by: str = "",
    ) -> dict[str, Any]:
        """Open one collaboration run in the ``running`` state."""

        self.conn.execute(
            "INSERT INTO collab_runs"
            " (run_id, project_id, paper_ref, state, reviewer_count, task_count,"
            "  failed_tasks, total_tokens, estimated_cost_usd, execution_mode,"
            "  review_run_id, created_at, finished_at, created_by)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                run_id,
                project_id,
                paper_ref,
                "running",
                int(reviewer_count),
                int(task_count),
                0,
                0,
                0.0,
                execution_mode,
                "",
                _now(),
                "",
                created_by,
            ),
        )
        self.conn.commit()
        return self.get_collab_run(project_id, run_id)

    def finish_collab_run(
        self,
        project_id: str,
        run_id: str,
        *,
        state: str,
        failed_tasks: int = 0,
        total_tokens: int = 0,
        estimated_cost_usd: float = 0.0,
        review_run_id: str = "",
    ) -> dict[str, Any]:
        self.conn.execute(
            "UPDATE collab_runs SET state=?, failed_tasks=?, total_tokens=?,"
            " estimated_cost_usd=?, review_run_id=?, finished_at=?"
            " WHERE project_id=? AND run_id=?",
            (
                state,
                int(failed_tasks),
                int(total_tokens),
                float(estimated_cost_usd),
                review_run_id,
                _now(),
                project_id,
                run_id,
            ),
        )
        self.conn.commit()
        return self.get_collab_run(project_id, run_id)

    def get_collab_run(self, project_id: str, run_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM collab_runs WHERE project_id=? AND run_id=?",
            (project_id, run_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown collaboration run: {run_id}")
        return self._collab_run_row(dict(row))

    def list_collab_runs(
        self, project_id: str, *, limit: int = 50
    ) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM collab_runs WHERE project_id=?"
            " ORDER BY created_at DESC, run_id LIMIT ?",
            (project_id, int(limit)),
        ).fetchall()
        return [self._collab_run_row(dict(row)) for row in rows]

    def add_collab_task(
        self,
        project_id: str,
        task_id: str,
        run_id: str,
        *,
        agent_id: str = "",
        role: str = "",
    ) -> dict[str, Any]:
        self.conn.execute(
            "INSERT INTO collab_tasks"
            " (task_id, run_id, project_id, agent_id, role, state, attempts,"
            "  elapsed_ms, prompt_tokens, completion_tokens, total_tokens,"
            "  finding_count, error, started_at, finished_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                task_id,
                run_id,
                project_id,
                agent_id,
                role,
                "pending",
                0,
                0,
                0,
                0,
                0,
                0,
                "",
                "",
                "",
            ),
        )
        self.conn.commit()
        return self.get_collab_task(project_id, task_id)

    def update_collab_task(
        self,
        project_id: str,
        task_id: str,
        *,
        state: str,
        attempts: int = 0,
        elapsed_ms: int = 0,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int = 0,
        finding_count: int = 0,
        error: str = "",
        started_at: str = "",
        finished_at: str = "",
    ) -> dict[str, Any]:
        self.conn.execute(
            "UPDATE collab_tasks SET state=?, attempts=?, elapsed_ms=?,"
            " prompt_tokens=?, completion_tokens=?, total_tokens=?,"
            " finding_count=?, error=?, started_at=?, finished_at=?"
            " WHERE project_id=? AND task_id=?",
            (
                state,
                int(attempts),
                int(elapsed_ms),
                int(prompt_tokens),
                int(completion_tokens),
                int(total_tokens),
                int(finding_count),
                error,
                started_at,
                finished_at,
                project_id,
                task_id,
            ),
        )
        self.conn.commit()
        return self.get_collab_task(project_id, task_id)

    def get_collab_task(self, project_id: str, task_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM collab_tasks WHERE project_id=? AND task_id=?",
            (project_id, task_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown collaboration task: {task_id}")
        return self._collab_task_row(dict(row))

    def list_collab_tasks(
        self, project_id: str, run_id: str
    ) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM collab_tasks WHERE project_id=? AND run_id=?"
            " ORDER BY started_at, task_id",
            (project_id, run_id),
        ).fetchall()
        return [self._collab_task_row(dict(row)) for row in rows]

    @staticmethod
    def _collab_run_row(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "runId": row.get("run_id", ""),
            "projectId": row.get("project_id", ""),
            "paperRef": row.get("paper_ref", ""),
            "state": row.get("state", ""),
            "reviewerCount": int(row.get("reviewer_count") or 0),
            "taskCount": int(row.get("task_count") or 0),
            "failedTasks": int(row.get("failed_tasks") or 0),
            "totalTokens": int(row.get("total_tokens") or 0),
            "estimatedCostUsd": float(row.get("estimated_cost_usd") or 0.0),
            "executionMode": row.get("execution_mode", ""),
            "reviewRunId": row.get("review_run_id", ""),
            "createdAt": row.get("created_at", ""),
            "finishedAt": row.get("finished_at", ""),
            "createdBy": row.get("created_by", ""),
        }

    @staticmethod
    def _collab_task_row(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "taskId": row.get("task_id", ""),
            "runId": row.get("run_id", ""),
            "projectId": row.get("project_id", ""),
            "agentId": row.get("agent_id", ""),
            "role": row.get("role", ""),
            "state": row.get("state", ""),
            "attempts": int(row.get("attempts") or 0),
            "elapsedMs": int(row.get("elapsed_ms") or 0),
            "promptTokens": int(row.get("prompt_tokens") or 0),
            "completionTokens": int(row.get("completion_tokens") or 0),
            "totalTokens": int(row.get("total_tokens") or 0),
            "findingCount": int(row.get("finding_count") or 0),
            "error": row.get("error", ""),
            "startedAt": row.get("started_at", ""),
            "finishedAt": row.get("finished_at", ""),
        }

    # ------------------------------------------------ research loop runs (RC20)
    def add_research_loop_run(
        self,
        project_id: str,
        run_id: str,
        *,
        topic: str = "",
        paper_ref: str = "",
        step_count: int = 0,
        options: dict[str, Any] | None = None,
        created_by: str = "",
    ) -> dict[str, Any]:
        self.conn.execute(
            "INSERT INTO research_loop_runs"
            " (run_id, project_id, topic, paper_ref, state, step_count,"
            "  completed_steps, blocked_steps, failed_steps, options_json,"
            "  created_at, finished_at, created_by)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                run_id,
                project_id,
                topic,
                paper_ref,
                "running",
                int(step_count),
                0,
                0,
                0,
                json.dumps(options or {}, ensure_ascii=False, sort_keys=True),
                _now(),
                "",
                created_by,
            ),
        )
        self.conn.commit()
        return self.get_research_loop_run(project_id, run_id)

    def finish_research_loop_run(
        self,
        project_id: str,
        run_id: str,
        *,
        state: str,
        completed_steps: int,
        blocked_steps: int,
        failed_steps: int,
    ) -> dict[str, Any]:
        self.conn.execute(
            "UPDATE research_loop_runs SET state=?, completed_steps=?,"
            " blocked_steps=?, failed_steps=?, finished_at=?"
            " WHERE project_id=? AND run_id=?",
            (
                state,
                int(completed_steps),
                int(blocked_steps),
                int(failed_steps),
                _now(),
                project_id,
                run_id,
            ),
        )
        self.conn.commit()
        return self.get_research_loop_run(project_id, run_id)

    def get_research_loop_run(self, project_id: str, run_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM research_loop_runs WHERE project_id=? AND run_id=?",
            (project_id, run_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown research loop run: {run_id}")
        return self._research_loop_run_row(dict(row))

    def list_research_loop_runs(
        self, project_id: str, *, limit: int = 50
    ) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM research_loop_runs WHERE project_id=?"
            " ORDER BY created_at DESC, run_id LIMIT ?",
            (project_id, int(limit)),
        ).fetchall()
        return [self._research_loop_run_row(dict(row)) for row in rows]

    def add_research_loop_step(
        self,
        project_id: str,
        step_id: str,
        run_id: str,
        *,
        name: str,
        ordinal: int = 0,
    ) -> dict[str, Any]:
        self.conn.execute(
            "INSERT INTO research_loop_steps"
            " (step_id, run_id, project_id, name, ordinal, state, detail_json,"
            "  error, started_at, finished_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                step_id,
                run_id,
                project_id,
                name,
                int(ordinal),
                "pending",
                "{}",
                "",
                "",
                "",
            ),
        )
        self.conn.commit()
        return self.get_research_loop_step(project_id, step_id)

    def update_research_loop_step(
        self,
        project_id: str,
        step_id: str,
        *,
        state: str,
        detail: dict[str, Any] | None = None,
        error: str = "",
        started_at: str = "",
        finished_at: str = "",
    ) -> dict[str, Any]:
        self.conn.execute(
            "UPDATE research_loop_steps SET state=?, detail_json=?, error=?,"
            " started_at=?, finished_at=? WHERE project_id=? AND step_id=?",
            (
                state,
                json.dumps(detail or {}, ensure_ascii=False, sort_keys=True),
                error,
                started_at,
                finished_at,
                project_id,
                step_id,
            ),
        )
        self.conn.commit()
        return self.get_research_loop_step(project_id, step_id)

    def get_research_loop_step(self, project_id: str, step_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM research_loop_steps WHERE project_id=? AND step_id=?",
            (project_id, step_id),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown research loop step: {step_id}")
        return self._research_loop_step_row(dict(row))

    def list_research_loop_steps(
        self, project_id: str, run_id: str
    ) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM research_loop_steps WHERE project_id=? AND run_id=?"
            " ORDER BY ordinal, step_id",
            (project_id, run_id),
        ).fetchall()
        return [self._research_loop_step_row(dict(row)) for row in rows]

    @staticmethod
    def _research_loop_run_row(row: dict[str, Any]) -> dict[str, Any]:
        try:
            options = json.loads(row.get("options_json") or "{}")
        except json.JSONDecodeError:
            options = {}
        return {
            "runId": row.get("run_id", ""),
            "projectId": row.get("project_id", ""),
            "topic": row.get("topic", ""),
            "paperRef": row.get("paper_ref", ""),
            "state": row.get("state", ""),
            "stepCount": int(row.get("step_count") or 0),
            "completedSteps": int(row.get("completed_steps") or 0),
            "blockedSteps": int(row.get("blocked_steps") or 0),
            "failedSteps": int(row.get("failed_steps") or 0),
            "options": options,
            "createdAt": row.get("created_at", ""),
            "finishedAt": row.get("finished_at", ""),
            "createdBy": row.get("created_by", ""),
        }

    @staticmethod
    def _research_loop_step_row(row: dict[str, Any]) -> dict[str, Any]:
        try:
            detail = json.loads(row.get("detail_json") or "{}")
        except json.JSONDecodeError:
            detail = {}
        return {
            "stepId": row.get("step_id", ""),
            "runId": row.get("run_id", ""),
            "projectId": row.get("project_id", ""),
            "name": row.get("name", ""),
            "ordinal": int(row.get("ordinal") or 0),
            "state": row.get("state", ""),
            "detail": detail,
            "error": row.get("error", ""),
            "startedAt": row.get("started_at", ""),
            "finishedAt": row.get("finished_at", ""),
        }

    def save_thesis_document(self, project_id: str, kind: str, doc_id: str, body: Any) -> dict[str, Any]:
        now = _now()
        payload = json.dumps(body, sort_keys=True, ensure_ascii=False)
        existing = self.conn.execute(
            "SELECT 1 FROM thesis_documents WHERE project_id=? AND kind=? AND doc_id=?",
            (project_id, kind, doc_id),
        ).fetchone()
        if existing is not None and kind == "claim":
            # Claims are the migration source for the evidence graph: an
            # overwrite would silently change the evidence base the graph was
            # built from. Refuse to replace a claim document in place.
            raise StoreError(
                f"claim document {doc_id!r} already exists; refusing to overwrite"
            )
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


    # ------------------------------------------------------------ conversations
    def add_conversation(self, title: str = "New conversation", project_id: str = "", kind: str = "general") -> dict[str, Any]:
        conversation_id = f"conv_{uuid.uuid4().hex[:12]}"
        now = _now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO conversations (conversation_id, project_id, title, kind, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (conversation_id, project_id, title[:200], kind, now, now),
            )
        return self.get_conversation(conversation_id)

    def get_conversation(self, conversation_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT conversation_id, project_id, title, kind, created_at, updated_at "
            "FROM conversations WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown conversation {conversation_id}")
        return dict(row)

    def list_conversations(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT conversation_id, project_id, title, kind, created_at, updated_at "
            "FROM conversations ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def update_conversation(self, conversation_id: str, title: str | None = None, project_id: str | None = None) -> dict[str, Any]:
        fields: dict[str, Any] = {}
        if title is not None:
            fields["title"] = title[:200]
        if project_id is not None:
            fields["project_id"] = project_id
        assignments = ", ".join(f"{k} = ?" for k in fields)
        if assignments:
            assignments += ", "
        assignments += "updated_at = ?"
        with self.conn:
            self.conn.execute(
                f"UPDATE conversations SET {assignments} WHERE conversation_id = ?",
                list(fields.values()) + [_now(), conversation_id],
            )
        return self.get_conversation(conversation_id)

    def delete_conversation(self, conversation_id: str) -> bool:
        cursor = self.conn.execute("DELETE FROM conversations WHERE conversation_id = ?", (conversation_id,))
        self.conn.commit()
        return cursor.rowcount > 0

    def add_conversation_message(self, conversation_id: str, role: str, content: str, meta: Any = None) -> dict[str, Any]:
        message_id = f"msg_{uuid.uuid4().hex[:12]}"
        now = _now()
        payload = json.dumps(meta or {}, ensure_ascii=False)
        with self.conn:
            self.conn.execute(
                "INSERT INTO conversation_messages (message_id, conversation_id, role, content, meta, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (message_id, conversation_id, role, content, payload, now),
            )
            self.conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE conversation_id = ?",
                (now, conversation_id),
            )
        return self.get_conversation_message(message_id)

    def get_conversation_message(self, message_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT message_id, conversation_id, role, content, meta, created_at "
            "FROM conversation_messages WHERE message_id = ?",
            (message_id,),
        ).fetchone()
        if row is None:
            raise StoreError(f"unknown message {message_id}")
        return dict(row)

    def list_conversation_messages(self, conversation_id: str, limit: int = 500) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT message_id, conversation_id, role, content, meta, created_at "
            "FROM conversation_messages WHERE conversation_id = ? ORDER BY created_at ASC, rowid ASC LIMIT ?",
            (conversation_id, limit),
        ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            try:
                item["meta"] = json.loads(item["meta"])
            except json.JSONDecodeError:
                item["meta"] = {}
            out.append(item)
        return out

