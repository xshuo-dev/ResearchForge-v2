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


class StoreExecutionMixin:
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
