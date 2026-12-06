"""RC11.7-C: OpenHands cross-process recovery validation.

Process A opens the store, drives a real durable checkpoint, then dies hard
(``os._exit``) leaving the task mid-flight. Process B is a brand-new process
that reopens the same SQLite database and resumes the task. Recovery must come
from the real verified checkpoint and must not re-execute a completed external
side effect. The AgentRunner uses a deterministic fake adapter so no model is
called; every checkpoint, event and task row is a real database row.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from runtime.sidecar.store import Store

ROOT = Path(__file__).resolve().parents[2]


_CHILD = '''
import os, sys
from pathlib import Path

sys.path.insert(0, r"{root}")
from runtime.adapters.openhands.agent_runtime import OpenHandsAgentRuntime
from runtime.harness.agent_runner import AgentRunner
from runtime.harness.durable import DurableState, DurableTaskEngine
from runtime.harness.runtime_adapter import ExecutionContext
from runtime.sidecar.store import Store


class FakeProvider:
    name = "fake"; model = "fake-model"; base_url = "http://127.0.0.1:1"
    def require_key(self):
        return "fake-key"


class FakeAdapter:
    def __init__(self, config, recorder, task_id):
        self.recorder = recorder; self.task_id = task_id
        self.ran = []
    def build(self):
        return self
    def run_prompt(self, prompt):
        self.ran.append(prompt)
    def is_waiting_for_confirmation(self):
        return False
    def interrupt(self):
        pass
    def close(self):
        return {{}}


def build_runtime(store):
    runner = AgentRunner(
        store,
        provider_factory=lambda: FakeProvider(),
        adapter_factory=lambda config, recorder, task_id: FakeAdapter(config, recorder, task_id),
    )
    return OpenHandsAgentRuntime(runner, store=store)


mode = sys.argv[1]
db = sys.argv[2]
project_id = sys.argv[3]
task_id = sys.argv[4]

store = Store(db)
if mode == "crash":
    engine = DurableTaskEngine(store, worker_id="proc-a")
    engine.register(project_id, "cross-process", task_id=task_id)
    engine.transition(task_id, DurableState.QUEUED)
    engine.acquire(task_id)
    engine.transition(task_id, DurableState.RUNNING)
    # Record an external side effect as committed so we can prove it is not
    # re-executed after recovery.
    engine.begin_tool(task_id, attempt=1, tool_name="search", args={{"q": "x"}})
    engine.record_effect(task_id, effect_key="side-effect", status="committed")
    engine.write_checkpoint(task_id, payload={{"stage": "midway"}})
    store.close()
    # Die hard without any cleanup, as if the process was killed mid-flight.
    os._exit(3)

if mode == "resume":
    engine = DurableTaskEngine(store, worker_id="proc-b")
    runtime = build_runtime(store)
    info = runtime.checkpoint(task_id)
    assert info["available"] is True and info["verified"] is True, info
    # Process A died holding the lease; a real restart recovers the abandoned
    # task first (releasing the stale lease) before resuming.
    recovered = engine.recover(force=True)
    assert any(item["task_id"] == task_id for item in recovered)
    handle = runtime.resume(
        task_id,
        resume_context={{
            "prompt": "continue the research",
            "project_id": project_id,
            "title": "recovered task",
            "workspace": str(Path(store.dir) / "project"),
        }},
    )
    assert handle.checkpoint_id
    assert handle.accepted is True
    assert engine.state(task_id) == DurableState.RUNNING
    # The committed side effect must not be re-executed by the resumed attempt.
    eff = engine.list_effects(task_id)[0]
    assert eff["status"] == "committed"
    # The tool invocation row from before the crash is unchanged and there is
    # still exactly one: the resumed attempt did not re-execute the side effect.
    row = store.conn.execute(
        "SELECT COUNT(*) AS c FROM tool_invocations WHERE task_id = ? AND attempt = 1 AND tool_name = 'search'",
        (task_id,),
    ).fetchone()
    assert int(row["c"]) == 1
    store.close()
    print("RESUME_OK")
'''


def _write_child(tmp_path: Path) -> Path:
    script = tmp_path / "_rc11_7_child.py"
    script.write_text(_CHILD.format(root=str(ROOT)), encoding="utf-8")
    return script


def _run(script: Path, mode: str, db: Path, project_id: str, task_id: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(script), mode, str(db), project_id, task_id],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_openhands_recovers_across_process_boundary(scratch: Path):
    store = Store(scratch / "rf.db")
    root = scratch / "project"
    root.mkdir(parents=True, exist_ok=True)
    project = store.add_project("cross-process", str(root))
    store.close()

    script = _write_child(scratch)
    db = scratch / "rf.db"
    task_id = "task_xproc"

    # Process A: writes a real checkpoint then dies hard.
    crashed = _run(script, "crash", db, project["project_id"], task_id)
    assert crashed.returncode == 3, crashed.stderr

    # The database is intact after the hard crash.
    check = Store(db)
    assert check.conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    check.close()

    # Process B: brand-new process resumes from the verified checkpoint.
    resumed = _run(script, "resume", db, project["project_id"], task_id)
    assert resumed.returncode == 0, resumed.stderr
    assert "RESUME_OK" in resumed.stdout
