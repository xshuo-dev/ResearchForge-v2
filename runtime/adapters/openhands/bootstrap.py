"""Environment bootstrap that must run *before* ``openhands.sdk`` is imported.

The OpenHands SDK freezes several module-level path constants at import time
(``openhands.sdk.utils.path``), and it defaults its user persistence tree to
``~/.openhands``. On a restricted Windows machine that directory may be
unwritable -- and inside the ResearchForge audit sandbox it is *definitely*
unwritable, which surfaces as ``PermissionError: [WinError 5] ...
C:\\Users\\<user>\\.openhands`` several seconds into a run.

:func:`prepare_runtime_env` therefore redirects every piece of agent state into
the run directory and prepends the research venv to ``PATH`` so that the agent's
``python`` is the venv interpreter (the one that has matplotlib), not the system
one.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def prepare_runtime_env(state_dir: Path, venv_scripts: Path | None = None) -> dict[str, str]:
    """Point OpenHands state, matplotlib cache and PATH at ``state_dir``.

    Idempotent. Returns the variables it set so the caller can log them as
    evidence. Must be called before the first ``import openhands``.
    """
    state_dir = Path(state_dir).resolve()
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "mpl").mkdir(parents=True, exist_ok=True)

    applied: dict[str, str] = {}

    os.environ["OH_PERSISTENCE_DIR"] = str(state_dir / "openhands")
    applied["OH_PERSISTENCE_DIR"] = os.environ["OH_PERSISTENCE_DIR"]

    os.environ["MPLCONFIGDIR"] = str(state_dir / "mpl")
    applied["MPLCONFIGDIR"] = os.environ["MPLCONFIGDIR"]

    os.environ.setdefault("PYTHONUTF8", "1")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    applied["PYTHONUTF8"] = os.environ["PYTHONUTF8"]
    applied["PYTHONIOENCODING"] = os.environ["PYTHONIOENCODING"]

    os.environ.setdefault("OPENHANDS_SUPPRESS_BANNER", "1")

    # The SDK's file editor persists a per-edit history blob under %TEMP%. When
    # the machine's temp directory is not writable for this process (audited:
    # a sandbox-owned TEMP), every edit raises
    #   "Error executing tool 'file_editor': [Errno 13] Permission denied:
    #    ...\\oh_editor_history_<rand>\\<sha>.json"
    # and the agent burns an extra model turn recovering. Redirect TEMP for the
    # whole runtime instead.
    temp_dir = state_dir / "temp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    for name in ("TEMP", "TMP", "TMPDIR"):
        os.environ[name] = str(temp_dir)
        applied[name] = str(temp_dir)

    if venv_scripts is not None:
        scripts = str(Path(venv_scripts).resolve())
        current = os.environ.get("PATH", "")
        if scripts.lower() not in current.lower():
            os.environ["PATH"] = scripts + os.pathsep + current
        applied["PATH_PREFIX"] = scripts

    if "openhands.sdk" in sys.modules:
        applied["WARNING"] = (
            "openhands.sdk was already imported; OH_PERSISTENCE_DIR may be ignored "
            "by module-level constants that were frozen at import time"
        )
    return applied
