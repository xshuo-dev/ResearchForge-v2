"""Host diagnostics for the workbench (P1-14).

Only facts we can read from the OS are reported. A missing GPU is reported as
``null`` with a reason, never invented, because the UI shows this to someone
deciding whether the machine can run a job.
"""

from __future__ import annotations
import logging

import os
import platform
import shutil
import subprocess
import sys
from typing import Any

import psutil



_log = logging.getLogger(__name__)
def _cpu_name() -> str | None:
    if os.name != "nt":
        return platform.processor() or None
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"],
            capture_output=True,
            text=True,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        value = out.stdout.strip()
        return value.splitlines()[0] if value else None
    except Exception:  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
        _log.debug("suppressed exception at %s:%d: %s", __name__, 33, sys.exc_info()[1])
        return None


def _gpu() -> list[dict[str, Any]]:
    if os.name != "nt":
        return []
    try:
        out = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM,DriverVersion | ConvertTo-Json -Compress",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        import json

        text = out.stdout.strip()
        if not text:
            return []
        data = json.loads(text)
        rows = data if isinstance(data, list) else [data]
        return [
            {
                "name": row.get("Name"),
                "vramBytes": row.get("AdapterRAM"),
                "driver": row.get("DriverVersion"),
            }
            for row in rows
        ]
    except Exception:  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
        _log.debug("suppressed exception at %s:%d: %s", __name__, 68, sys.exc_info()[1])
        return []


def describe() -> dict[str, Any]:
    memory = psutil.virtual_memory()
    disk = None
    try:
        usage = psutil.disk_usage(os.getcwd())
        disk = {"totalBytes": usage.total, "freeBytes": usage.free}
    except Exception:  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
        _log.debug("suppressed exception at %s:%d: %s", __name__, 78, sys.exc_info()[1])
        disk = None
    gpus = _gpu()
    return {
        "os": {
            "name": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
        },
        "cpu": {
            "logical": os.cpu_count(),
            "physical": psutil.cpu_count(logical=False),
            "name": _cpu_name(),
            "usagePercent": psutil.cpu_percent(interval=None),
        },
        "memory": {
            "totalBytes": memory.total,
            "availableBytes": memory.available,
            "usedPercent": memory.percent,
        },
        "disk": disk,
        "python": {
            "version": sys.version.split()[0],
            "implementation": platform.python_implementation(),
            "executable": sys.executable,
            "venv": sys.prefix != sys.base_prefix,
        },
        "gpu": gpus,
        "gpuNote": None if gpus else "no GPU was reported by the operating system",
        "tools": {
            "node": shutil.which("node"),
            "git": shutil.which("git"),
            "cargo": shutil.which("cargo"),
        },
    }
