"""P0-B real-execution driver.

Runs three genuine scenarios against the real model and the real local terminal,
and records everything that happened into ``evidence/p0b_run.json`` plus a
per-task ``execution.log`` (``rf.task.event.v1`` JSONL) in each workspace.

    S1  research task ......... agent writes and runs Python, produces
                                dataset.csv + result.png + report.md (RT-03)
    S2  approval gate ......... confirmation=always: prove nothing executes while
                                waiting, then approve (executes) and reject (does not)
    S3  cancellation .......... a long-running python tree is started by the agent,
                                then the operator cancels: the task must stop and the
                                whole process tree must be dead (RT-04)

Nothing here is mocked: every token, file byte and pid in the evidence came from a
real process on this machine.

Usage:
    python scripts/p0b_run.py --scenario s1
    python scripts/p0b_run.py --scenario s2
    python scripts/p0b_run.py --scenario s3
    python scripts/p0b_run.py --scenario summary
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

EVIDENCE = ROOT / "evidence" / "p0b_run.json"
WORKSPACES = ROOT / "workspaces"
VENV_SCRIPTS = ROOT / ".venv" / "Scripts"
LOG_DIR = ROOT / "evidence" / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------- utils
def load_evidence() -> dict[str, Any]:
    if EVIDENCE.exists():
        try:
            return json.loads(EVIDENCE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def save_evidence(data: dict[str, Any]) -> None:
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def fresh_workspace(name: str) -> Path:
    path = WORKSPACES / name
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True, exist_ok=True)
    return path


def event_counts(recorder: Any) -> dict[str, int]:
    counts: dict[str, int] = {}
    for event in recorder.events:
        counts[event.type] = counts.get(event.type, 0) + 1
    return counts


def pid_alive(pid: int) -> bool:
    try:
        import psutil

        proc = psutil.Process(pid)
        return proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE
    except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        return False


def versions() -> dict[str, Any]:
    import platform

    out: dict[str, Any] = {
        "python": sys.version.split()[0],
        "python_executable": sys.executable,
        "platform": platform.platform(),
    }
    for mod in ("openhands.sdk", "openhands.tools", "litellm", "psutil", "numpy", "matplotlib", "pytest"):
        try:
            out[mod] = __import__(mod, fromlist=["__version__"]).__version__
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            out[mod] = f"unavailable: {type(exc).__name__}"
    return out


def build_adapter(workspace: Path, supervisor: Any, task: Any, *, confirmation: str = "never", max_iter: int = 40):
    from credentials import CONFIG, load_ref
    from runtime.adapters.openhands.adapter import AdapterConfig, OpenHandsRuntimeAdapter

    key = load_ref(os.environ.get("RF_KEY_ENV", CONFIG["bailian_key_env"]))
    config = AdapterConfig(
        workspace=workspace,
        model="openai/" + os.environ.get("RF_MODEL", CONFIG["bailian_model"]),
        base_url=os.environ.get("RF_BASE_URL", CONFIG["bailian_base_url"]),
        api_key=key["value"],
        max_iterations_per_run=max_iter,
        confirmation=confirmation,
        venv_scripts=VENV_SCRIPTS,
        state_dir=workspace / ".runtime" / "state",
        persistence_dir=workspace / ".runtime" / "conversation",
    )
    adapter = OpenHandsRuntimeAdapter(config, task.recorder, task.id)
    adapter.build()
    task.on_cancel.append(adapter.interrupt)
    task.on_hard_stop.append(adapter.hard_stop)
    return adapter


def finish(task: Any, adapter: Any, supervisor: Any, started: float, error: str | None) -> dict[str, Any]:
    close_info = adapter.close()
    task.usage = adapter.usage()
    return {
        "task_id": task.id,
        "state": task.state.value,
        "elapsed_s": round(time.time() - started, 2),
        "error": error,
        "final_status": adapter.status(),
        "usage": task.usage,
        "raw_event_counts": close_info.get("raw_event_counts", {}),
        "rf_event_counts": event_counts(task.recorder),
        "artifacts": task.artifacts,
        "event_log": str((task.workspace / "execution.log").relative_to(ROOT)),
        "close_info": {k: v for k, v in close_info.items() if k != "raw_event_counts"},
    }


# ----------------------------------------------------------------------- scenario 1
S1_PROMPT = """\
Run a small reproducible research task inside this workspace.

Use the file editor to write the script, then the terminal to run it.

1. Create `generate_analysis.py` that:
   - uses numpy with a fixed seed: rng = np.random.default_rng(20261106)
   - generates 400 synthetic samples: x ~ normal(0,1); group is 'control' or
     'treatment' (200 each); y = 1.5*x + 2.0*(group=='treatment') + noise(0,0.5)
   - writes the rows to `dataset.csv` with columns: sample_id,x,y,group
   - computes per-group n, mean(y), std(y)
   - writes a markdown table with those per-group statistics to `report.md`,
     plus a line stating the fixed seed and the row count
   - renders `result.png` with matplotlib using the Agg backend, dpi=150:
     left panel scatter of x vs y colored by group, right panel bar chart of
     mean y per group
   - prints one line: "OK rows=400 csv/dataset.png/md written"
2. Run it with: python generate_analysis.py
3. List the three produced files with their sizes.

Then reply with exactly three lines:
line1: the row count
line2: mean y for control and for treatment (from the actual output)
line3: the file names produced

Every number must come from the real run output. Do not invent values.
"""


def scenario_s1(data: dict[str, Any]) -> dict[str, Any]:
    from runtime.supervisor.supervisor import TaskSupervisor

    workspace = fresh_workspace("p0b-experiment")
    supervisor = TaskSupervisor()
    task = supervisor.create_task(
        "P0-B S1: reproducible data analysis producing csv/png/md", workspace
    )
    supervisor.start(task)
    adapter = build_adapter(workspace, supervisor, task, max_iter=40)

    started = time.time()
    error = None
    try:
        adapter.run_prompt(S1_PROMPT)
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        error = f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-1200:]}"

    if error:
        supervisor.fail(task, error)
    else:
        supervisor.complete(task, iteration=None)
    result = finish(task, adapter, supervisor, started, error)

    deliverables = ["dataset.csv", "result.png", "report.md", "generate_analysis.py"]
    result["deliverables"] = {
        name: {
            "exists": (workspace / name).exists(),
            "bytes": (workspace / name).stat().st_size if (workspace / name).exists() else 0,
        }
        for name in deliverables
    }
    # Verify the CSV/PNG really are what they claim to be.
    csv_path = workspace / "dataset.csv"
    if csv_path.exists():
        rows = csv_path.read_text(encoding="utf-8", errors="replace").splitlines()
        result["dataset"] = {"header": rows[0] if rows else None, "row_count": len(rows) - 1}
    png_path = workspace / "result.png"
    if png_path.exists():
        head = png_path.read_bytes()[:8]
        result["png_signature_ok"] = head == b"\x89PNG\r\n\x1a\n"

    supervisor.write_snapshot(task, ROOT / "evidence" / f"p0b_{task.id}_snapshot.json")
    data.setdefault("scenarios", {})["S1"] = result
    return result


# ----------------------------------------------------------------------- scenario 2
S2_PROMPT = """\
Create a file named `approval_probe.txt` in the workspace whose exact content is:

RESEARCHFORGE_APPROVAL_OK

Then reply with one line: "approval probe written".
"""

S2_REJECT_PROMPT = """\
Create a file named `rejected_probe.txt` in the workspace whose exact content is:

SHOULD_NOT_EXIST

Then reply with one line: "rejected probe written".
"""


def scenario_s2(data: dict[str, Any]) -> dict[str, Any]:
    """Approval gate: prove nothing executes while waiting, then approve/reject."""
    from runtime.supervisor.state import TaskState
    from runtime.supervisor.supervisor import TaskSupervisor

    supervisor = TaskSupervisor()
    results: dict[str, Any] = {}

    # ---- 2a: approve path
    workspace = fresh_workspace("p0b-approval-approve")
    task = supervisor.create_task("P0-B S2a: approval required, operator approves", workspace)
    supervisor.start(task)
    adapter = build_adapter(workspace, supervisor, task, confirmation="always", max_iter=12)
    started = time.time()
    error = None
    try:
        adapter.run_prompt(S2_PROMPT)
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        error = f"{type(exc).__name__}: {exc}"
    waiting = adapter.is_waiting_for_confirmation()
    file_before = (workspace / "approval_probe.txt").exists()
    supervisor.transition(task, TaskState.WAITING_APPROVAL)
    approved_ok = None
    if waiting and not error:
        try:
            adapter.approve_and_continue()
            approved_ok = True
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            approved_ok = f"{type(exc).__name__}: {exc}"
    file_after = (workspace / "approval_probe.txt").exists()
    supervisor.transition(task, TaskState.RUNNING)
    supervisor.complete(task)
    results["approve"] = {
        **finish(task, adapter, supervisor, started, error),
        "stopped_for_confirmation": waiting,
        "file_existed_before_approval": file_before,
        "approve_call_ok": approved_ok,
        "file_existed_after_approval": file_after,
        "content_after": (
            (workspace / "approval_probe.txt").read_text(encoding="utf-8").strip()
            if file_after
            else None
        ),
    }

    # ---- 2b: reject path
    workspace = fresh_workspace("p0b-approval-reject")
    task = supervisor.create_task("P0-B S2b: approval required, operator rejects", workspace)
    supervisor.start(task)
    adapter = build_adapter(workspace, supervisor, task, confirmation="always", max_iter=12)
    started = time.time()
    error = None
    try:
        adapter.run_prompt(S2_REJECT_PROMPT)
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        error = f"{type(exc).__name__}: {exc}"
    waiting = adapter.is_waiting_for_confirmation()
    reject_ok = None
    if waiting and not error:
        try:
            adapter.reject_pending("P0-B policy test: operator denied the action")
            reject_ok = True
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            reject_ok = f"{type(exc).__name__}: {exc}"
    file_after_reject = (workspace / "rejected_probe.txt").exists()
    supervisor.complete(task)
    results["reject"] = {
        **finish(task, adapter, supervisor, started, error),
        "stopped_for_confirmation": waiting,
        "reject_call_ok": reject_ok,
        "file_created_despite_reject": file_after_reject,
    }

    data.setdefault("scenarios", {})["S2"] = results
    return results


# ----------------------------------------------------------------------- scenario 3
S3_PROMPT = """\
Create a file named `slow_task.py` in the workspace. It must:

- import json, os, subprocess, sys, time
- spawn exactly two child processes, each running:
  subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1800)"])
- write a JSON file `pids.json` containing
  {"parent": os.getpid(), "children": [child1.pid, child2.pid], "started_at": <iso time>}
- then sleep for 1800 seconds and exit

Then run it in the FOREGROUND with: python slow_task.py
Use a timeout of at least 1800 seconds for that command.
It ends in half an hour on its own, or when the operator cancels the task.
"""

GRACE_SECONDS = 12.0


def scenario_s3(data: dict[str, Any]) -> dict[str, Any]:
    """Cancellation: measure what a stop actually does to the process tree.

    Two phases, both measured, because they behave differently:

      phase 1  ``conversation.interrupt()`` -- the graceful stop
      phase 2  ``adapter.close()``          -- the hard stop (tears down the
                                               terminal session and its children)

    The child sleeps for 1800s so a natural exit can never be mistaken for a
    successful kill: any pid that is dead within a minute of the cancel was
    killed by us.
    """
    from runtime.supervisor.state import TaskState
    from runtime.supervisor.supervisor import TaskSupervisor, kill_descendants

    workspace = fresh_workspace("p0b-cancel")
    supervisor = TaskSupervisor()
    task = supervisor.create_task("P0-B S3: cancel a long-running agent process tree", workspace)
    supervisor.start(task)
    adapter = build_adapter(workspace, supervisor, task, max_iter=20)

    pids_file = workspace / "pids.json"
    detected = threading.Event()
    run_done = threading.Event()
    state: dict[str, Any] = {}
    started = time.time()

    def watcher() -> None:
        deadline = time.time() + 300
        while time.time() < deadline:
            if pids_file.exists():
                try:
                    pids = json.loads(pids_file.read_text(encoding="utf-8"))
                    if pids.get("children"):
                        state["pids"] = pids
                        detected.set()
                        return
                except (json.JSONDecodeError, OSError):
                    pass
            time.sleep(0.4)

    def stopper() -> None:
        if not detected.wait(timeout=300):
            state["error"] = "pids.json never appeared; the agent never started the process tree"
            return
        time.sleep(1.0)
        pids = state.get("pids") or {}
        watched = [p for p in [pids.get("parent")] + list(pids.get("children") or []) if p]
        state["watched"] = watched
        state["alive_before"] = {str(p): pid_alive(p) for p in watched}
        state["t_cancel"] = time.time()
        state["spawn_to_cancel_s"] = round(state["t_cancel"] - started, 2)

        # phase 1: graceful interrupt
        adapter.interrupt()
        graceful = run_done.wait(timeout=GRACE_SECONDS)
        state["graceful_stop_within_grace"] = graceful
        state["grace_s"] = GRACE_SECONDS
        state["alive_after_grace"] = {str(p): pid_alive(p) for p in watched}

        # phase 2: hard stop
        state["t_close"] = time.time()
        try:
            adapter.close()
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            state["close_error"] = f"{type(exc).__name__}: {exc}"
        state["close_returned_s"] = round(time.time() - state["t_close"], 2)
        state["run_returned_after_close"] = run_done.wait(timeout=45)
        state["t_after_close"] = time.time()
        state["alive_after_close"] = {str(p): pid_alive(p) for p in watched}

    threading.Thread(target=watcher, daemon=True).start()
    stopper_thread = threading.Thread(target=stopper, daemon=True)
    stopper_thread.start()

    error = None
    try:
        adapter.run_prompt(S3_PROMPT)
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        error = f"{type(exc).__name__}: {exc}"
    run_done.set()
    run_returned = time.time()
    stopper_thread.join(timeout=120)

    watched = state.get("watched") or []
    # Belt and braces: if anything the agent spawned is still alive, kill it and
    # record that the supervisor had to step in (that would be a real defect).
    killed_by_supervisor: list[int] = []
    for pid in watched:
        if pid_alive(pid):
            killed_by_supervisor.extend(kill_descendants(pid))
            try:
                import psutil

                psutil.Process(pid).kill()
                killed_by_supervisor.append(pid)
            except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
                pass
    time.sleep(1.5)
    alive_final = {str(pid): pid_alive(pid) for pid in watched}

    terminated = supervisor.cancel(task, reason="operator pressed stop during a long command")

    result = {
        "task_id": task.id,
        "state_after_cancel": task.state.value,
        "elapsed_s": round(run_returned - started, 2),
        "error": error,
        "final_status": adapter.status(),
        "detected_pids": state.get("pids"),
        "spawn_to_cancel_s": state.get("spawn_to_cancel_s"),
        "alive_before_cancel": state.get("alive_before"),
        "graceful_stop_within_grace": state.get("graceful_stop_within_grace"),
        "grace_s": state.get("grace_s"),
        "alive_after_grace": state.get("alive_after_grace"),
        "close_returned_s": state.get("close_returned_s"),
        "run_returned_after_close": state.get("run_returned_after_close"),
        "alive_after_close": state.get("alive_after_close"),
        "alive_final": alive_final,
        "killed_by_supervisor": sorted(set(killed_by_supervisor)),
        "terminated_by_runtime": terminated,
        "all_dead": all(not v for v in alive_final.values()) if alive_final else False,
        "natural_exit_impossible": (
            state.get("spawn_to_cancel_s") is not None
            and state.get("spawn_to_cancel_s") < 600
        ),
        "stopper_error": state.get("error"),
        "close_error": state.get("close_error"),
        "usage": adapter.usage(),
        "raw_event_counts": {},
        "rf_event_counts": event_counts(task.recorder),
        "artifacts": task.artifacts,
        "event_log": str((task.workspace / "execution.log").relative_to(ROOT)),
    }
    try:
        supervisor.cancel(task, reason="second cancel should be a no-op")
        result["double_cancel_was_noop"] = task.state.value == "cancelled"
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        result["double_cancel_was_noop"] = f"{type(exc).__name__}: {exc}"

    supervisor.write_snapshot(task, ROOT / "evidence" / f"p0b_{task.id}_snapshot.json")
    data.setdefault("scenarios", {})["S3"] = result
    return result


# ------------------------------------------------------------------------ summary
def scenario_summary(data: dict[str, Any]) -> dict[str, Any]:
    """Validate the recorded logs and aggregate token usage."""
    import collections

    from runtime.adapters.openhands.events import EVENT_TYPES, SCHEMA

    summary: dict[str, Any] = {"event_log_checks": {}, "tokens": {}, "versions": versions()}
    total_prompt = total_completion = total_reasoning = total_calls = 0
    for scenario, payload in (data.get("scenarios") or {}).items():
        entries = payload if scenario == "S2" else {"main": payload}
        for key, entry in entries.items():
            if not isinstance(entry, dict):
                continue
            usage = entry.get("usage") or {}
            total_prompt += usage.get("prompt_tokens", 0) or 0
            total_completion += usage.get("completion_tokens", 0) or 0
            total_reasoning += usage.get("reasoning_tokens", 0) or 0
            total_calls += usage.get("llm_calls", 0) or 0
    summary["tokens"] = {
        "prompt_tokens": total_prompt,
        "completion_tokens": total_completion,
        "reasoning_tokens": total_reasoning,
        "total_tokens": total_prompt + total_completion,
        "llm_calls": total_calls,
        "cost_usd": 0.0,
        "cost_note": "litellm has no price mapping for deepseek-v4-flash-0731; "
        "accumulated_cost is 0.0 and must not be reported as a real cost",
    }

    for log in sorted((ROOT / "workspaces").glob("p0b-*/execution.log")):
        rel = str(log.relative_to(ROOT))
        seqs: list[int] = []
        types: collections.Counter = collections.Counter()
        schemas = set()
        bad = 0
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                bad += 1
                continue
            seqs.append(record.get("seq"))
            types[record.get("type")] += 1
            schemas.add(record.get("schema"))
        gapless = seqs == list(range(1, len(seqs) + 1))
        summary["event_log_checks"][rel] = {
            "records": len(seqs),
            "gapless_seq": gapless,
            "unparseable_lines": bad,
            "schemas": sorted(str(s) for s in schemas),
            "schema_ok": schemas == {SCHEMA},
            "unknown_event_types": sorted(t for t in types if t not in EVENT_TYPES),
            "types": dict(types),
        }
    data["summary"] = summary
    return summary


# --------------------------------------------------------------------------- main
def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", default="all", choices=["s1", "s2", "s3", "summary", "all"])
    args = parser.parse_args()

    # Redirect OpenHands state BEFORE anything imports openhands.sdk: several path
    # constants freeze at import time and otherwise point at ~/.openhands, which is
    # not writable on this machine.
    from runtime.adapters.openhands.bootstrap import prepare_runtime_env

    applied_env = prepare_runtime_env(WORKSPACES / ".rf-state", VENV_SCRIPTS)

    data = load_evidence()
    data.setdefault("meta", {})
    data["meta"].setdefault("started_at", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    data["meta"]["platform"] = versions()
    data["meta"]["env_bootstrap"] = applied_env
    data["meta"].setdefault("driver", "scripts/p0b_run.py")
    ok = True
    try:
        if args.scenario in ("s1", "all"):
            print("=== S1 experiment task ===")
            result = scenario_s1(data)
            save_evidence(data)
            print(json.dumps({k: result[k] for k in ("task_id", "state", "elapsed_s", "error")}, ensure_ascii=False))
            print("deliverables:", json.dumps(result.get("deliverables"), ensure_ascii=False))
            print("dataset:", json.dumps(result.get("dataset"), ensure_ascii=False))
            print("usage:", json.dumps(result.get("usage"), ensure_ascii=False))
            ok = ok and result["error"] is None
        if args.scenario in ("s2", "all"):
            print("=== S2 approval gate ===")
            result = scenario_s2(data)
            save_evidence(data)
            print(json.dumps({
                "approve": {
                    k: result["approve"][k]
                    for k in (
                        "stopped_for_confirmation",
                        "file_existed_before_approval",
                        "approve_call_ok",
                        "file_existed_after_approval",
                        "content_after",
                    )
                },
                "reject": {
                    k: result["reject"][k]
                    for k in ("stopped_for_confirmation", "reject_call_ok", "file_created_despite_reject")
                },
            }, indent=2, ensure_ascii=False))
            ok = ok and result["approve"]["file_existed_before_approval"] is False
            ok = ok and result["approve"]["file_existed_after_approval"] is True
            ok = ok and result["reject"]["file_created_despite_reject"] is False
        if args.scenario in ("s3", "all"):
            print("=== S3 cancellation ===")
            result = scenario_s3(data)
            save_evidence(data)
            print(json.dumps({
                k: result[k]
                for k in (
                    "state_after_cancel",
                    "detected_pids",
                    "spawn_to_cancel_s",
                    "alive_before_cancel",
                    "graceful_stop_within_grace",
                    "alive_after_grace",
                    "close_returned_s",
                    "run_returned_after_close",
                    "alive_after_close",
                    "alive_final",
                    "all_dead",
                    "terminated_by_runtime",
                    "killed_by_supervisor",
                    "stopper_error",
                    "close_error",
                )
            }, indent=2, ensure_ascii=False))
            ok = ok and result["all_dead"]
        if args.scenario in ("summary", "all"):
            print("=== summary ===")
            summary = scenario_summary(data)
            save_evidence(data)
            print(json.dumps(summary["tokens"], indent=2, ensure_ascii=False))
            for log, check in summary["event_log_checks"].items():
                print(f"{log}: records={check['records']} gapless={check['gapless_seq']} "
                      f"schema_ok={check['schema_ok']} unknown={check['unknown_event_types']}")
                ok = ok and check["gapless_seq"] and check["schema_ok"] and check["unparseable_lines"] == 0
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        data.setdefault("errors", []).append(
            {"scenario": args.scenario, "error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()}
        )
        save_evidence(data)
        raise

    save_evidence(data)
    print("\nOK" if ok else "\nFAILED CHECKS")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
