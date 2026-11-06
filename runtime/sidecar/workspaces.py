"""Workspace scanning for the local sidecar (read-only, replay mode).

Same rules the desktop shell already enforces: only directories directly under the
configured workspaces root, only `execution.log` files that parse as the
`rf.task.event.v1` contract, and a bounded number of runs so a huge folder cannot
stall the UI.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

SCHEMA = "rf.task.event.v1"
RUN_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
TERMINAL = {
    "task.completed": "completed",
    "task.failed": "failed",
    "task.cancelled": "cancelled",
    "task.paused": "paused",
}
MAX_RUNS = 200
HIDDEN = {".runtime", ".git", ".venv", "__pycache__", "node_modules"}



def display_path(path: Path) -> str:
    """Windows canonicalize() returns a \\?\ verbatim path; the UI never wants it."""
    text = str(path)
    if text.startswith("\\\\?\\UNC\\"):
        return "\\\\" + text[len("\\\\?\\UNC\\"):]
    if text.startswith("\\\\?\\"):
        return text[len("\\\\?\\"):]
    return text


def valid_run_id(value: str) -> bool:
    return bool(RUN_ID_RE.match(value)) and ".." not in value


def parse_log(path: Path) -> tuple[list[dict[str, Any]], int]:
    events: list[dict[str, Any]] = []
    unparseable = 0
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                unparseable += 1
                continue
            if isinstance(record, dict):
                events.append(record)
            else:
                unparseable += 1
    return events, unparseable


def derive_state(events: list[dict[str, Any]]) -> str:
    state = "unknown"
    for event in events:
        kind = str(event.get("type", ""))
        if kind in TERMINAL:
            state = TERMINAL[kind]
        elif kind == "task.started" and state == "unknown":
            state = "running"
    return state


def run_info(run_dir: Path) -> dict[str, Any] | None:
    log = run_dir / "execution.log"
    if not log.is_file():
        return None
    events, unparseable = parse_log(log)
    if not events:
        return None
    stats = log.stat()
    seqs = [event.get("seq") for event in events]
    artifacts = sorted(
        {
            str(event.get("payload", {}).get("path"))
            for event in events
            if event.get("type") == "artifact.created" and event.get("payload", {}).get("path")
        }
    )
    return {
        "id": run_dir.name,
        "workspace": display_path(run_dir),
        "records": len(events),
        "gapless": seqs == list(range(1, len(events) + 1)),
        "task_id": events[0].get("task_id"),
        "state": derive_state(events),
        "bytes": stats.st_size,
        "modified_ms": int(stats.st_mtime * 1000),
        "artifacts": artifacts,
        "event_types": sorted({str(event.get("type", "")) for event in events}),
        "schema": events[0].get("schema"),
        "unparseable": unparseable,
    }


def list_runs(root: Path) -> list[dict[str, Any]]:
    if not root.is_dir():
        return []
    runs: list[dict[str, Any]] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name in HIDDEN or not valid_run_id(child.name):
            continue
        info = run_info(child)
        if info:
            runs.append(info)
        if len(runs) >= MAX_RUNS:
            break
    runs.sort(key=lambda item: item["modified_ms"], reverse=True)
    return runs


def read_events(root: Path, run_id: str) -> dict[str, Any]:
    if not valid_run_id(run_id):
        raise ValueError(f"invalid run id: {run_id}")
    run_dir = (root / run_id).resolve()
    if run_dir.parent != root.resolve():
        raise ValueError("run escapes the workspaces root")
    log = run_dir / "execution.log"
    if not log.is_file():
        raise FileNotFoundError(f"no execution.log for run {run_id}")
    events, unparseable = parse_log(log)
    return {
        "runId": run_id,
        "records": len(events),
        "unparseable": unparseable,
        "events": events,
    }
