"""Staged research workflow on LangGraph (P4-02).

The graph is the only thing that advances stages (see ADR 0007). Each node does one
bounded piece of work and returns a small state delta; the checkpointer persists the
result so a crash or a pause resumes exactly where it stopped.

Stages:

    plan → retrieve → experiment → verify → review (human) → write

- ``plan``       chooses the outline for the degree (undergraduate / postgraduate)
- ``retrieve``   asks a literature provider for sources (real Crossref by default)
- ``experiment`` runs a CPU template against a dataset and records real metrics
- ``verify``     compares a drafted report against those metrics
- ``review``     interrupts and waits for a human decision (approve / reject)
- ``write``      renders the report and returns the artifact paths

Nothing in this module invents results: the experiment node calls
``runtime.research.skills``, the verify node calls ``runtime.research.verifier``,
and the retrieve node calls whatever provider it is given (default: the real
Crossref client from ``runtime.thesis.literature``).
"""

from __future__ import annotations
import logging
import sys

import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, TypedDict

UNDERGRADUATE_STAGES = ("plan", "retrieve", "experiment", "verify", "review", "write")
POSTGRADUATE_EXTRA = ("replicate",)
MAX_SOURCES = 25
DEFAULT_SEED = 20261107



_log = logging.getLogger(__name__)
class WorkflowError(RuntimeError):
    """Raised when the workflow is asked to do something it cannot do honestly."""


class _State(TypedDict, total=False):
    run_id: str
    project_id: str
    title: str
    degree: str
    stages: list[str]
    steps: list[dict[str, Any]]
    sources: list[dict[str, Any]]
    metrics: dict[str, float]
    artifacts: list[str]
    draft: str
    verification: dict[str, Any]
    decision: str
    report_path: str
    error: str
    seed: int
    dataset: str
    workspace: str


@dataclass(frozen=True)
class StageOutcome:
    stage: str
    ok: bool
    detail: Mapping[str, Any]
    at: str


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class LiteratureProvider(Protocol):
    def search(self, query: str, *, limit: int = 5) -> list[Mapping[str, Any]]: ...


@dataclass
class ResearchWorkflow:
    """A checkpointer-backed research workflow.

    ``saver_factory`` returns a context manager for a LangGraph saver; the sidecar
    passes ``SqliteSaver.from_conn_string(<db>)``. ``literature`` is any object with
    a ``search`` method; tests inject a stub that returns fixed records, production
    injects the real Crossref client.
    """

    saver_factory: Callable[[], Any]
    literature: LiteratureProvider | None = None
    seed: int = DEFAULT_SEED
    workspace: Path | None = None

    def _stages(self, degree: str) -> list[str]:
        if degree == "undergraduate":
            return list(UNDERGRADUATE_STAGES)
        if degree == "postgraduate":
            return list(UNDERGRADUATE_STAGES[:5]) + list(POSTGRADUATE_EXTRA) + ["write"]
        raise WorkflowError(f"unknown degree: {degree}")

    # -- nodes -------------------------------------------------------------
    def _plan(self, state: _State) -> dict[str, Any]:
        stages = self._stages(state.get("degree", "undergraduate"))
        plan = {
            "question": state.get("title", ""),
            "stages": stages,
            "degree": state.get("degree"),
            "seed": self.seed,
        }
        return {
            "stages": stages,
            "steps": state.get("steps", []) + [{"stage": "plan", "at": _now(), "detail": plan}],
        }

    def _retrieve(self, state: _State) -> dict[str, Any]:
        query = state.get("title", "")
        sources: list[dict[str, Any]] = []
        notes = []
        if self.literature is None:
            notes.append("no literature provider configured; the retrieve stage returned nothing")
        else:
            try:
                found = self.literature.search(query, limit=5)
            except Exception as exc:  # noqa: BLE001 - a provider failure is recorded, not hidden
                _log.debug("suppressed exception at %s:%d: %s", __name__, 124, sys.exc_info()[1])
                found = []
                notes.append(f"provider failed: {type(exc).__name__}: {exc}")
            for item in list(found)[:MAX_SOURCES]:
                record = dict(item) if isinstance(item, Mapping) else {"title": str(item)}
                sources.append(record)
        return {
            "sources": sources,
            "steps": state.get("steps", [])
            + [{"stage": "retrieve", "at": _now(), "detail": {"sources": len(sources), "notes": notes}}],
        }

    def _experiment(self, state: _State) -> dict[str, Any]:
        from runtime.research import skills

        dataset = state.get("dataset")
        if not dataset:
            raise WorkflowError("the experiment stage needs a dataset path in the state")
        path = Path(dataset)
        if not path.is_file():
            raise WorkflowError(f"dataset does not exist: {path}")
        rows = _read_jsonl_or_csv(path)
        result = skills.group_statistics(rows, group="group", value="y")
        metrics = dict(result.metrics)
        artifacts: list[str] = []
        if self.workspace is not None:
            self.workspace.mkdir(parents=True, exist_ok=True)
            metrics_path = self.workspace / f"metrics-{state.get('run_id', 'run')}.json"
            skills.write_metrics(metrics_path, result)
            artifacts.append(str(metrics_path))
            try:
                plot = skills.plot_groups(
                    rows,
                    group="group",
                    x="x",
                    y="y",
                    out=self.workspace / f"result-{state.get('run_id', 'run')}.png",
                )
                artifacts.append(plot["path"])
            except skills.SkillError as exc:
                metrics["plot_failed"] = 1.0
                artifacts.append(f"plot skipped: {exc}")
        return {
            "metrics": metrics,
            "artifacts": artifacts,
            "steps": state.get("steps", [])
            + [{"stage": "experiment", "at": _now(), "detail": result.describe()}],
        }

    def _draft(self, state: _State) -> str:
        metrics = state.get("metrics", {})
        groups = sorted({key.split("_", 1)[1] for key in metrics if key.startswith("mean_")})
        lines = [f"# {state.get('title', 'research report')}", "", "## Measured results", ""]
        for group in groups:
            # Labels are the metric names themselves so the verifier can tie every
            # number back to a measurement without guessing.
            lines.append(
                f"- n_{group} = {metrics.get(f'n_{group}', 0.0):.0f}, "
                f"mean_{group} = {metrics.get(f'mean_{group}', 0.0):.6f}, "
                f"std_{group} = {metrics.get(f'std_{group}', 0.0):.6f}"
            )
        lines.append("")
        lines.append("## Sources")
        for index, source in enumerate(state.get("sources", []), start=1):
            title = source.get("title") or "untitled"
            lines.append(f"{index}. {title} [{index}]")
        if not state.get("sources"):
            lines.append("(no sources were retrieved)")
        return "\n".join(lines) + "\n"

    def _verify(self, state: _State) -> dict[str, Any]:
        from runtime.research import verifier

        draft = self._draft(state)
        report = verifier.verify_report(draft, state.get("metrics", {}))
        citations = verifier.citations_are_resolvable(
            draft, [str(index) for index in range(1, len(state.get("sources", [])) + 1)]
        )
        verification = {"numbers": report, "citations": citations}
        return {
            "draft": draft,
            "verification": verification,
            "steps": state.get("steps", [])
            + [
                {
                    "stage": "verify",
                    "at": _now(),
                    "detail": {"numbers": report["counts"], "citationsMissing": citations["missing"]},
                }
            ],
        }

    def _review(self, state: _State) -> dict[str, Any]:
        from langgraph.types import interrupt

        answer = interrupt(
            {
                "question": "approve the experiment results before the report is written?",
                "metrics": {key: round(value, 6) for key, value in sorted(state.get("metrics", {}).items())},
                "verification": state.get("verification", {}).get("numbers", {}).get("counts", {}),
                "sources": len(state.get("sources", [])),
            }
        )
        decision = str(answer or "").strip().lower()
        if decision not in {"approve", "approved", "reject", "rejected"}:
            raise WorkflowError(f"unexpected review decision: {answer!r}")
        status = "approved" if decision.startswith("approv") else "rejected"
        return {
            "decision": status,
            "steps": state.get("steps", []) + [{"stage": "review", "at": _now(), "detail": {"decision": status}}],
        }

    def _write(self, state: _State) -> dict[str, Any]:
        if state.get("decision") == "rejected":
            return {
                "report_path": "",
                "steps": state.get("steps", []) + [{"stage": "write", "at": _now(), "detail": {"skipped": "rejected"}}],
            }
        workspace = self.workspace or Path(".")
        workspace.mkdir(parents=True, exist_ok=True)
        path = workspace / f"report-{state.get('run_id', 'run')}.md"
        path.write_text(state.get("draft", ""), encoding="utf-8")
        return {
            "report_path": str(path),
            "artifacts": list(state.get("artifacts", [])) + [str(path)],
            "steps": state.get("steps", []) + [{"stage": "write", "at": _now(), "detail": {"path": str(path)}}],
        }

    def _gate_after_review(self, state: _State) -> str:
        return "write" if state.get("decision") == "approved" else "write"

    # -- graph -------------------------------------------------------------
    def build(self):
        from langgraph.graph import END, START, StateGraph

        graph = StateGraph(_State)
        graph.add_node("plan", self._plan)
        graph.add_node("retrieve", self._retrieve)
        graph.add_node("experiment", self._experiment)
        graph.add_node("verify", self._verify)
        graph.add_node("review", self._review)
        graph.add_node("write", self._write)
        graph.add_edge(START, "plan")
        graph.add_edge("plan", "retrieve")
        graph.add_edge("retrieve", "experiment")
        graph.add_edge("experiment", "verify")
        graph.add_edge("verify", "review")
        graph.add_edge("review", "write")
        graph.add_edge("write", END)
        return graph.compile(checkpointer=self.saver_factory())

    # -- public API --------------------------------------------------------
    def start(self, *, run_id: str, project_id: str, title: str, degree: str, dataset: Path | str) -> dict[str, Any]:
        from langgraph.types import Command  # noqa: F401 - imported for clarity of the resume contract

        compiled = self.build()
        state: _State = {  # type: ignore[typeddict-item]
            "run_id": run_id,
            "project_id": project_id,
            "title": title,
            "degree": degree,
            "dataset": str(dataset),
            "seed": self.seed,
            "steps": [],
            "sources": [],
            "metrics": {},
            "artifacts": [],
        }
        config = {"configurable": {"thread_id": run_id}}
        started = time.monotonic()
        result = compiled.invoke(state, config)
        return self._summary(compiled, config, result, started, run_id)

    def resume(self, *, run_id: str, decision: str) -> dict[str, Any]:
        from langgraph.types import Command

        compiled = self.build()
        config = {"configurable": {"thread_id": run_id}}
        started = time.monotonic()
        result = compiled.invoke(Command(resume=decision), config)
        return self._summary(compiled, config, result, started, run_id)

    def status(self, *, run_id: str) -> dict[str, Any]:
        compiled = self.build()
        config = {"configurable": {"thread_id": run_id}}
        snapshot = compiled.get_state(config)
        interrupted = bool(snapshot.next)
        payload = None
        for task in getattr(snapshot, "tasks", ()) or ():
            for item in getattr(task, "interrupts", ()) or ():
                payload = getattr(item, "value", None)
        return {
            "runId": run_id,
            "next": list(snapshot.next),
            "waiting": interrupted,
            "request": payload,
            "values": {key: value for key, value in (snapshot.values or {}).items() if key != "draft"},
        }

    def _summary(self, compiled, config, result, started: float, run_id: str) -> dict[str, Any]:
        snapshot = compiled.get_state(config)
        waiting = bool(snapshot.next)
        values = dict(result or {})
        return {
            "runId": run_id,
            "seconds": round(time.monotonic() - started, 3),
            "waiting": waiting,
            "next": list(snapshot.next),
            "request": (
                None
                if not waiting
                else next(
                    (
                        getattr(item, "value", None)
                        for task in (getattr(snapshot, "tasks", ()) or ())
                        for item in (getattr(task, "interrupts", ()) or ())
                    ),
                    None,
                )
            ),
            "decision": values.get("decision"),
            "steps": values.get("steps", []),
            "metrics": values.get("metrics", {}),
            "verification": _verification_payload(values.get("verification") or {}),
            "artifacts": values.get("artifacts", []),
            "reportPath": values.get("report_path", ""),
            "sources": len(values.get("sources", [])),
        }



def _verification_payload(raw: dict[str, Any]) -> dict[str, Any]:
    """Flatten the verifier output so the UI reads one shape, not two."""

    numbers = dict(raw.get("numbers") or {})
    claims = [
        {
            "label": item.get("label", ""),
            "claimed": item.get("value"),
            "actual": item.get("measured"),
            "status": item.get("status", "unverified"),
            "note": item.get("note", ""),
        }
        for item in (numbers.get("claims") or [])
    ]
    return {
        "ok": bool(numbers.get("ok")),
        "counts": dict(numbers.get("counts") or {}),
        "claims": claims,
        "needsReview": list(numbers.get("needs_review") or []),
        "citations": dict(raw.get("citations") or {}),
    }


def _read_jsonl_or_csv(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    stripped = text.strip()
    if stripped.startswith("[") and stripped.endswith("]"):
        return list(json.loads(stripped))
    lines = [line for line in stripped.splitlines() if line.strip()]
    if not lines:
        raise WorkflowError(f"dataset is empty: {path}")
    if lines[0].startswith("{"):
        return [json.loads(line) for line in lines]
    header = [cell.strip() for cell in lines[0].split(",")]
    rows = []
    for line in lines[1:]:
        cells = [cell.strip() for cell in line.split(",")]
        if len(cells) != len(header):
            continue
        rows.append(dict(zip(header, cells)))
    return rows


__all__ = [
    "DEFAULT_SEED",
    "LiteratureProvider",
    "MAX_SOURCES",
    "POSTGRADUATE_EXTRA",
    "ResearchWorkflow",
    "StageOutcome",
    "UNDERGRADUATE_STAGES",
    "WorkflowError",
]
