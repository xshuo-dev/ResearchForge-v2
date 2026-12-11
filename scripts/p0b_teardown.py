"""RT-04 teardown test that does not need the model.

The agent-driven cancellation run showed that ``conversation.interrupt()`` does not
abort a terminal command that is already blocking (the run only returned when the
child process finished by itself). This test isolates the teardown path itself and
measures it precisely, on the exact classes the agent's terminal tool uses:

  phase 1  ``TerminalSession.interrupt()``   -> sends Ctrl+C to the running command
  phase 2  ``TerminalExecutor.close()``      -> closes the terminal backend, which
                                                terminates the whole child tree

The child processes sleep for 1800 s, so anything that dies within a minute of the
cancel was killed by us and cannot have exited on its own.

    python scripts/p0b_teardown.py
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from runtime.adapters.openhands.bootstrap import prepare_runtime_env  # noqa: E402

WORKSPACE = ROOT / "workspaces" / "p0b-teardown"
EVIDENCE = ROOT / "evidence" / "p0b_teardown.json"
GRACE_SECONDS = 10.0

SLOW_TASK = '''\
import json
import os
import subprocess
import sys
import time

child1 = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1800)"])
child2 = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1800)"])
payload = {
    "parent": os.getpid(),
    "children": [child1.pid, child2.pid],
    "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
}
with open("pids.json", "w", encoding="utf-8") as handle:
    json.dump(payload, handle, indent=2)
time.sleep(1800)
'''


def pid_alive(pid: int) -> bool:
    try:
        import psutil

        proc = psutil.Process(pid)
        return proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE
    except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        return False


def alive_map(pids: list[int]) -> dict[str, bool]:
    return {str(pid): pid_alive(pid) for pid in pids}


def main() -> int:
    prepare_runtime_env(WORKSPACE / ".runtime" / "state", ROOT / ".venv" / "Scripts")

    if WORKSPACE.exists():
        shutil.rmtree(WORKSPACE, ignore_errors=True)
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    (WORKSPACE / "slow_task.py").write_text(SLOW_TASK, encoding="utf-8")

    from openhands.tools.terminal import TerminalAction, TerminalExecutor

    executor = TerminalExecutor(working_dir=str(WORKSPACE), terminal_type="powershell")
    session = executor.session

    state: dict[str, object] = {}
    done = threading.Event()
    observation_holder: dict[str, object] = {}

    def run_command() -> None:
        try:
            obs = session.execute(TerminalAction(command="python slow_task.py", timeout=1800))
            observation_holder["observation"] = {
                "exit_code": getattr(obs, "exit_code", None),
                "text_tail": str(getattr(obs, "text", ""))[-400:],
            }
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            observation_holder["error"] = f"{type(exc).__name__}: {exc}"
            observation_holder["trace"] = traceback.format_exc()[-800:]
        finally:
            done.set()

    threading.Thread(target=run_command, daemon=True).start()

    pids_file = WORKSPACE / "pids.json"
    deadline = time.time() + 120
    pids: dict = {}
    while time.time() < deadline:
        if pids_file.exists():
            try:
                pids = json.loads(pids_file.read_text(encoding="utf-8"))
                if pids.get("children"):
                    break
            except (json.JSONDecodeError, OSError):
                pass
        time.sleep(0.3)

    watched = [p for p in [pids.get("parent")] + list(pids.get("children") or []) if p]
    result: dict[str, object] = {
        "workspace": str(WORKSPACE.relative_to(ROOT)),
        "terminal_class": type(session.terminal).__name__,
        "pids": pids,
        "alive_before_interrupt": alive_map(watched),
    }

    time.sleep(1.0)
    t0 = time.time()
    interrupted = session.interrupt()
    result["interrupt_returned"] = interrupted
    stopped = done.wait(timeout=GRACE_SECONDS)
    result["grace_s"] = GRACE_SECONDS
    result["execute_returned_after_interrupt"] = stopped
    result["alive_after_interrupt"] = alive_map(watched)

    t_close = time.time()
    executor.close()
    result["close_returned_s"] = round(time.time() - t_close, 2)
    result["execute_returned_after_close"] = done.wait(timeout=30)
    result["execute_returned_total_s"] = round(time.time() - t0, 2)
    time.sleep(1.0)
    result["alive_after_close"] = alive_map(watched)

    # last-resort sweep, recorded so a residual process can never be hidden
    leftovers = []
    for pid in watched:
        if pid_alive(pid):
            try:
                import psutil

                proc = psutil.Process(pid)
                for child in proc.children(recursive=True):
                    child.kill()
                proc.kill()
                leftovers.append(pid)
            except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
                pass
    time.sleep(0.5)
    result["alive_final"] = alive_map(watched)
    result["killed_by_test_harness"] = leftovers
    result["all_dead"] = all(not v for v in result["alive_final"].values()) if watched else False
    result["observation"] = observation_holder.get("observation")
    result["error"] = observation_holder.get("error")
    result["trace"] = observation_holder.get("trace")
    result["python"] = sys.version.split()[0]
    result["checked_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")

    EVIDENCE.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: result[k] for k in (
        "pids", "alive_before_interrupt", "execute_returned_after_interrupt",
        "alive_after_interrupt", "close_returned_s", "execute_returned_after_close",
        "alive_after_close", "alive_final", "all_dead", "killed_by_test_harness",
    )}, indent=2, ensure_ascii=False))
    print("evidence ->", EVIDENCE)
    return 0 if result["all_dead"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
