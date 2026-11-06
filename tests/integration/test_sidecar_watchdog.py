"""The sidecar must not outlive a host that was killed (SEC-03)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _python() -> str:
    return sys.executable


def test_sidecar_exits_when_its_parent_disappears(scratch) -> None:
    parent = subprocess.Popen([_python(), "-c", "import time; time.sleep(30)"])
    env = os.environ.copy()
    env["RF_SIDECAR_TOKEN"] = "c" * 40
    sidecar = subprocess.Popen(
        [
            _python(),
            "-m",
            "runtime.sidecar",
            "--workspaces",
            str(REPO / "workspaces"),
            "--state-dir",
            str(scratch / "state"),
            "--port",
            "0",
            "--parent-pid",
            str(parent.pid),
            "--projects-root",
            str(scratch / "projects"),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        cwd=str(REPO),
    )
    try:
        ready = json.loads(sidecar.stdout.readline())
        assert ready["ready"] is True
        parent.kill()
        parent.wait(timeout=10)
        deadline = time.time() + 20
        while time.time() < deadline and sidecar.poll() is None:
            time.sleep(0.3)
        assert sidecar.poll() is not None, "the sidecar survived its parent"
    finally:
        if parent.poll() is None:
            parent.kill()
        if sidecar.poll() is None:
            sidecar.kill()
