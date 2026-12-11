"""Smoke test: build the adapter against the real model and run one tiny turn."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

os.environ.setdefault("OPENHANDS_SUPPRESS_BANNER", "1")

from credentials import CONFIG, load_ref  # noqa: E402
from runtime.adapters.openhands.bootstrap import prepare_runtime_env  # noqa: E402
from runtime.adapters.openhands.adapter import AdapterConfig, OpenHandsRuntimeAdapter  # noqa: E402
from runtime.supervisor.supervisor import TaskSupervisor  # noqa: E402

VENV_SCRIPTS = ROOT / ".venv" / "Scripts"


def main() -> int:
    key = load_ref(CONFIG["bailian_key_env"])
    workspace = ROOT / "workspaces" / "p0b-smoke"
    workspace.mkdir(parents=True, exist_ok=True)

    applied = prepare_runtime_env(workspace / ".runtime" / "state", VENV_SCRIPTS)
    print("env:", json.dumps(applied, ensure_ascii=False))

    supervisor = TaskSupervisor()
    task = supervisor.create_task("smoke: prove the agent runs a real command", workspace)
    config = AdapterConfig(
        workspace=workspace,
        model=f"openai/{CONFIG['bailian_model']}",
        base_url=CONFIG["bailian_base_url"],
        api_key=key["value"],
        max_iterations_per_run=12,
        venv_scripts=VENV_SCRIPTS,
        state_dir=workspace / ".runtime" / "state",
    )
    adapter = OpenHandsRuntimeAdapter(config, task.recorder, task.id)
    supervisor.start(task)
    task.on_cancel.append(adapter.interrupt)

    started = time.time()
    error = None
    try:
        adapter.build()
        adapter.run_prompt(
            "Use the terminal tool to run exactly: python -c \"print(6*7)\". "
            "Then reply with one short line containing that result."
        )
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        error = f"{type(exc).__name__}: {exc}"
    elapsed = round(time.time() - started, 2)

    task.usage = adapter.usage()
    if error:
        supervisor.fail(task, error)
    else:
        supervisor.complete(task)
    close_info = adapter.close()

    print("\n=== RESULT ===")
    print("elapsed_s:", elapsed)
    print("error:", error)
    print("status:", adapter.status())
    print("usage:", json.dumps(task.usage, ensure_ascii=False))
    print("raw_event_counts:", json.dumps(close_info.get("raw_event_counts", {})))
    print("rf event types:", {})
    counts: dict[str, int] = {}
    for event in task.recorder.events:
        counts[event.type] = counts.get(event.type, 0) + 1
    print("rf event counts:", json.dumps(counts, ensure_ascii=False))
    print("artifacts:", json.dumps(adapter.artifacts, ensure_ascii=False))
    print("\n=== last 12 rf events ===")
    for event in task.recorder.events[-12:]:
        payload = json.dumps(event.payload, ensure_ascii=False)
        print(f"[{event.seq:3d}] {event.type:<18} {event.raw_event_type or '-':<22} {payload[:160]}")
    return 0 if error is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
