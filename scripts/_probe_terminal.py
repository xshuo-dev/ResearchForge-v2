"""Can the SDK's terminal executor actually run a process inside this sandbox?"""
import inspect
import os
import sys
import time
import traceback
from pathlib import Path

os.environ.setdefault("OPENHANDS_SUPPRESS_BANNER", "1")

from openhands.tools.terminal import TerminalExecutor  # noqa: E402
from openhands.tools.terminal.definition import TerminalAction  # noqa: E402

print("TerminalExecutor.__init__:", inspect.signature(TerminalExecutor.__init__))

workdir = Path(r"E:\ResearchForge\workspaces\p0b-experiment")
workdir.mkdir(parents=True, exist_ok=True)

for terminal_type in (None, "subprocess", "powershell"):
    print("\n" + "=" * 70)
    print("terminal_type =", terminal_type)
    started = time.time()
    try:
        ex = TerminalExecutor(working_dir=str(workdir), terminal_type=terminal_type)
    except Exception:  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        traceback.print_exc()
        continue
    print(f"executor created in {time.time() - started:.2f}s: {type(ex).__name__}")
    inner = getattr(ex, "terminal", None) or getattr(ex, "_terminal", None)
    print("inner terminal:", type(inner).__name__ if inner else None)
    try:
        action = TerminalAction(command="echo RESEARCHFORGE_TERMINAL_OK")
        obs = ex(action)
        print("observation:", type(obs).__name__)
        for attr in ("content", "text", "output", "exit_code", "command", "metadata"):
            if hasattr(obs, attr):
                print(f"   {attr} = {repr(getattr(obs, attr))[:300]}")
    except Exception:  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        traceback.print_exc()
