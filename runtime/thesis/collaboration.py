"""RC19: multi-agent academic collaboration.

The RC6.5 review engine already knows *how* each specialist reviewer reasons. RC19 adds
the execution layer around it:

* every reviewer is bound to a real agent definition in the Agent Registry;
* reviewers run as independent, concurrent tasks over one immutable graph snapshot;
* a failing reviewer is retried, then recorded as a failed task with a critical
  ``reviewer_error`` finding -- it is never silently dropped;
* each task records attempts, elapsed time, token counts and its error;
* one collaboration run records the aggregate state (``completed`` / ``partial``),
  failed task count and cost estimate.

The reviewers are deterministic and evidence-backed, so this layer performs no model
call and therefore records zero tokens/cost. The fields exist so a future model-backed
reviewer can report real usage through the same contract instead of inventing it.
"""

from __future__ import annotations
import logging
import sys

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from runtime.thesis.evidence_graph import EvidenceGraphService, _now
from runtime.thesis.review_engine import (
    CRITICAL,
    DATA_REVIEWER,
    EVIDENCE_REVIEWER,
    LITERATURE_REVIEWER,
    METHODOLOGY_REVIEWER,
    REVIEWER_ROLES,
    ReviewEngine,
    ReviewFinding,
)

#: Reviewer role -> the registered agent that owns it. The mapping is explicit so a
#: run can prove which agent executed which task.
ROLE_AGENTS: dict[str, str] = {
    LITERATURE_REVIEWER: "literature-reviewer",
    EVIDENCE_REVIEWER: "evidence-reviewer",
    METHODOLOGY_REVIEWER: "methodology-reviewer",
    DATA_REVIEWER: "data-reviewer",
}

COMPLETED = "completed"
PARTIAL = "partial"
FAILED = "failed"



_log = logging.getLogger(__name__)
class CollaborationError(ValueError):
    """A collaboration request the layer refuses."""


class CollaborationService:
    """Dispatches the specialist reviewers as concurrent, recoverable tasks."""

    def __init__(
        self,
        store: Any,
        graph: EvidenceGraphService,
        engine: ReviewEngine | None = None,
        *,
        max_workers: int = 4,
        max_retries: int = 1,
        task_timeout_seconds: float = 600.0,
    ) -> None:
        self.store = store
        self.graph = graph
        self.engine = engine or ReviewEngine(graph, store)
        self.max_workers = max(1, int(max_workers))
        self.max_retries = max(0, int(max_retries))
        self.task_timeout_seconds = float(task_timeout_seconds)

    # ------------------------------------------------------------------ public
    def run_review(
        self,
        project_id: str,
        paper_ref: str = "",
        *,
        roles: list[str] | None = None,
        max_workers: int | None = None,
        max_retries: int | None = None,
        created_by: str = "",
    ) -> dict[str, Any]:
        """Run the selected reviewers concurrently and persist one collaboration run."""

        try:
            self.store.get_project(project_id)
        except Exception as error:  # noqa: BLE001 - normalize to this layer's error
            _log.debug("suppressed exception at %s:%d: %s", __name__, 91, sys.exc_info()[1])
            raise CollaborationError(f"unknown project {project_id}") from error

        selected = self._normalize_roles(roles)
        workers = self.max_workers if max_workers is None else max(1, int(max_workers))
        retries = self.max_retries if max_retries is None else max(0, int(max_retries))

        snapshot = self.engine.snapshot(project_id)
        run_id = "col_" + uuid.uuid4().hex[:16]
        self.store.add_collab_run(
            project_id,
            run_id,
            paper_ref=paper_ref,
            reviewer_count=len(selected),
            task_count=len(selected),
            execution_mode="deterministic",
            created_by=created_by,
        )
        tasks: list[dict[str, Any]] = []
        for role in selected:
            task_id = "tsk_" + uuid.uuid4().hex[:12]
            self.store.add_collab_task(
                project_id,
                task_id,
                run_id,
                agent_id=ROLE_AGENTS[role],
                role=role,
            )
            tasks.append({"task_id": task_id, "role": role})

        outcomes = self._dispatch(project_id, snapshot, tasks, workers, retries)

        findings: list[ReviewFinding] = []
        failed_tasks = 0
        total_tokens = 0
        for outcome in outcomes:
            findings.extend(outcome["findings"])
            total_tokens += int(outcome["total_tokens"])
            if outcome["state"] == FAILED:
                failed_tasks += 1
            self.store.update_collab_task(
                project_id,
                outcome["task_id"],
                state=outcome["state"],
                attempts=outcome["attempts"],
                elapsed_ms=outcome["elapsed_ms"],
                prompt_tokens=outcome["prompt_tokens"],
                completion_tokens=outcome["completion_tokens"],
                total_tokens=outcome["total_tokens"],
                finding_count=len(outcome["findings"]),
                error=outcome["error"],
                started_at=outcome["started_at"],
                finished_at=outcome["finished_at"],
            )

        conflicts = self.engine.detect_conflicts(project_id, snapshot, findings)
        report = self.engine.persist_review(
            project_id,
            paper_ref,
            findings,
            conflicts,
            run_id=run_id,
            reviewer_count=len(selected),
        )
        state = PARTIAL if failed_tasks else COMPLETED
        run = self.store.finish_collab_run(
            project_id,
            run_id,
            state=state,
            failed_tasks=failed_tasks,
            total_tokens=total_tokens,
            estimated_cost_usd=0.0,
            review_run_id=report["runId"],
        )
        return {
            "run": run,
            "tasks": self.store.list_collab_tasks(project_id, run_id),
            "review": report,
        }

    def list_runs(self, project_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        return self.store.list_collab_runs(project_id, limit=limit)

    def get_run(self, project_id: str, run_id: str) -> dict[str, Any]:
        run = self.store.get_collab_run(project_id, run_id)
        review: dict[str, Any] | None = None
        if run.get("reviewRunId"):
            try:
                review = self.engine.get_review(project_id, run["reviewRunId"])
            except Exception:  # noqa: BLE001 - the run row is still a valid record
                _log.debug("suppressed exception at %s:%d: %s", __name__, 180, sys.exc_info()[1])
                review = None
        return {
            "run": run,
            "tasks": self.store.list_collab_tasks(project_id, run_id),
            "review": review,
        }

    # ----------------------------------------------------------------- helpers
    def _normalize_roles(self, roles: list[str] | None) -> list[str]:
        if not roles:
            return list(REVIEWER_ROLES)
        selected: list[str] = []
        for role in roles:
            if role not in REVIEWER_ROLES:
                raise CollaborationError(f"unknown reviewer role: {role}")
            if role not in selected:
                selected.append(role)
        if not selected:
            raise CollaborationError("at least one reviewer role is required")
        return selected

    def _dispatch(
        self,
        project_id: str,
        snapshot: dict[str, Any],
        tasks: list[dict[str, Any]],
        workers: int,
        retries: int,
    ) -> list[dict[str, Any]]:
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="rc19-review") as pool:
            futures = {
                pool.submit(
                    self._execute_task, project_id, snapshot, task["role"], retries
                ): task
                for task in tasks
            }
            outcomes: list[dict[str, Any]] = []
            for future, task in futures.items():
                try:
                    outcome = future.result(timeout=self.task_timeout_seconds)
                except Exception as error:  # noqa: BLE001 - timeout or executor failure
                    _log.debug("suppressed exception at %s:%d: %s", __name__, 221, sys.exc_info()[1])
                    outcome = self._failed_outcome(task, retries + 1, error)
                outcome["task_id"] = task["task_id"]
                outcomes.append(outcome)
            return outcomes

    def _execute_task(
        self,
        project_id: str,
        snapshot: dict[str, Any],
        role: str,
        retries: int,
    ) -> dict[str, Any]:
        started_at = _now()
        start = time.perf_counter()
        last_error = ""
        attempts = 0
        for attempt in range(1, retries + 2):
            attempts = attempt
            try:
                findings = self.engine.run_role(project_id, role, snapshot)
                elapsed_ms = int((time.perf_counter() - start) * 1000)
                return {
                    "role": role,
                    "state": COMPLETED,
                    "findings": findings,
                    "attempts": attempts,
                    "elapsed_ms": elapsed_ms,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "total_tokens": 0,
                    "error": "",
                    "started_at": started_at,
                    "finished_at": _now(),
                }
            except Exception as error:  # noqa: BLE001 - retried, then reported
                _log.debug("suppressed exception at %s:%d: %s", __name__, 256, sys.exc_info()[1])
                last_error = f"{type(error).__name__}: {error}"
        return self._failed_outcome(
            {"role": role},
            attempts,
            RuntimeError(last_error or "reviewer failed"),
            started_at=started_at,
            elapsed_ms=int((time.perf_counter() - start) * 1000),
        )

    def _failed_outcome(
        self,
        task: dict[str, Any],
        attempts: int,
        error: Exception,
        *,
        started_at: str | None = None,
        elapsed_ms: int = 0,
    ) -> dict[str, Any]:
        role = task["role"]
        message = f"{role} failed: {type(error).__name__}: {error}"
        return {
            "role": role,
            "state": FAILED,
            "findings": [
                ReviewFinding(
                    reviewer=role,
                    category="reviewer_error",
                    severity=CRITICAL,
                    message=message,
                )
            ],
            "attempts": attempts,
            "elapsed_ms": elapsed_ms,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "error": message,
            "started_at": started_at or _now(),
            "finished_at": _now(),
        }


__all__ = [
    "ROLE_AGENTS",
    "COMPLETED",
    "PARTIAL",
    "FAILED",
    "CollaborationError",
    "CollaborationService",
]
