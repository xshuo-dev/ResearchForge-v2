#!/usr/bin/env python3
"""Build the static sample that `apps/web` renders when no backend is attached.

The web app is a real SPA that reuses `packages/workbench-ui`; what it must never do
is pretend to be a live agent. So this script only copies *already recorded* P0-B
evidence (`workspaces/p0b-*/execution.log`) into a JSON bundle, and the web client
labels every screen as a static replay sample.

Usage:  .venv/Scripts/python.exe scripts/make_web_sample.py
"""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORKSPACES = REPO / "workspaces"
OUT = REPO / "apps" / "web" / "src" / "sample.json"
SCHEMA = "rf.task.event.v1"
HIDDEN = {".runtime", ".git", ".venv", "__pycache__"}
TITLES = {
    "p0b-experiment": "可复现数据分析实验",
    "p0b-approval-approve": "审批通过后执行",
    "p0b-approval-reject": "审批被拒绝",
    "p0b-cancel": "长任务取消",
    "p0b-teardown": "进程树拆除测试",
}
PREVIEW_ORDER = ["dataset.csv", "result.png", "report.md", "generate_analysis.py", "execution.log"]


def derive_state(events: list[dict]) -> str:
    state = "unknown"
    for event in events:
        kind = event.get("type", "")
        if kind in ("task.completed", "task.failed", "task.cancelled", "task.paused"):
            state = kind.split(".", 1)[1]
        elif kind == "task.started" and state == "unknown":
            state = "running"
    return state


def read_events(path: Path) -> tuple[list[dict], int]:
    events: list[dict] = []
    unparseable = 0
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                unparseable += 1
    return events, unparseable


def file_nodes(run_dir: Path) -> list[dict]:
    nodes = []
    for path in sorted(run_dir.rglob("*")):
        rel = path.relative_to(run_dir)
        if any(part in HIDDEN for part in rel.parts):
            continue
        nodes.append(
            {
                "path": rel.as_posix(),
                "name": path.name,
                "isDir": path.is_dir(),
                "bytes": 0 if path.is_dir() else path.stat().st_size,
            }
        )
    return nodes


def preview(run_dir: Path, rel: str) -> dict | None:
    path = run_dir / rel
    if not path.is_file():
        return None
    data = path.read_bytes()
    kind = "text"
    if rel.endswith(".csv"):
        lines = data.decode("utf-8", "replace").splitlines()
        columns = lines[0].split(",") if lines else []
        rows = [line.split(",") for line in lines[1:21]]
        return {
            "kind": "table",
            "path": rel,
            "bytes": len(data),
            "columns": columns,
            "rows": rows,
            "totalRows": max(len(lines) - 1, 0),
            "shownRows": len(rows),
            "truncated": len(lines) - 1 > len(rows),
        }
    if rel.endswith(".png"):
        return {
            "kind": "image",
            "path": rel,
            "bytes": len(data),
            "mime": "image/png",
            "dataUrl": "data:image/png;base64," + base64.b64encode(data).decode("ascii"),
        }
    if rel.endswith(".md"):
        kind = "markdown"
    elif rel.endswith(".py"):
        kind = "code"
    elif rel.endswith(".json"):
        kind = "json"
    elif rel.endswith(".log"):
        kind = "text"
    return {
        "kind": kind,
        "path": rel,
        "bytes": len(data),
        "language": "python" if rel.endswith(".py") else None,
        "text": data.decode("utf-8", "replace")[:20000],
    }


def main() -> int:
    if not WORKSPACES.is_dir():
        print(f"missing workspaces dir: {WORKSPACES}", file=sys.stderr)
        return 2
    runs: list[dict] = []
    events: dict[str, list[dict]] = {}
    files: dict[str, list[dict]] = {}
    previews: dict[str, dict[str, dict]] = {}
    for run_dir in sorted(WORKSPACES.glob("p0b-*")):
        log = run_dir / "execution.log"
        if not log.is_file():
            continue
        run_id = run_dir.name
        records, unparseable = read_events(log)
        if not records:
            continue
        sequence = [event.get("seq") for event in records]
        runs.append(
            {
                "id": run_id,
                "workspace": str(run_dir),
                "records": len(records),
                "gapless": sequence == list(range(1, len(records) + 1)),
                "task_id": records[0].get("task_id"),
                "state": derive_state(records),
                "bytes": log.stat().st_size,
                "modified_ms": int(log.stat().st_mtime * 1000),
                "artifacts": sorted(
                    {
                        event["payload"]["path"]
                        for event in records
                        if event.get("type") == "artifact.created" and "path" in event.get("payload", {})
                    }
                ),
                "event_types": sorted({event.get("type", "") for event in records}),
                "schema": records[0].get("schema"),
                "unparseable": unparseable,
            }
        )
        events[run_id] = records
        files[run_id] = file_nodes(run_dir)
        previews[run_id] = {}
        for rel in PREVIEW_ORDER:
            payload = preview(run_dir, rel)
            if payload:
                previews[run_id][rel] = payload

    runs.sort(key=lambda item: item["modified_ms"], reverse=True)
    bundle = {
        "generatedFrom": "workspaces/p0b-*/execution.log (real P0-B evidence)",
        "generatedBy": "scripts/make_web_sample.py",
        "contract": {"schema": SCHEMA, "runtime": "openhands"},
        "runs": runs,
        "events": events,
        "files": files,
        "previews": previews,
        "titles": TITLES,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(bundle, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {OUT} {OUT.stat().st_size} bytes; runs={len(runs)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
