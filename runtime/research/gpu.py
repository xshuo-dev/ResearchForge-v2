"""GPU detection and honest degradation for P4-10.

Two rules decide everything here:

1. A GPU is reported only if the operating system says there is one. The probe
   reuses ``runtime.harness.hostinfo`` (which reads ``Win32_VideoController``) and
   never invents a device.
2. Torch is optional. If it is missing, or present but built without CUDA, or
   present with CUDA but unable to see a device, the profile says exactly which of
   those happened and the caller falls back to CPU instead of pretending.

``choose_device`` therefore returns a *decision*, not a guess: for GPU it demands
all three facts (OS device, torch CUDA build, usable device).
"""

from __future__ import annotations
import logging
import sys

import shutil
import subprocess
from dataclasses import dataclass
from typing import Any, Mapping

PROBE_TIMEOUT = 30.0
HOST_PROBE_TIMEOUT = 8.0



_log = logging.getLogger(__name__)
class GpuError(RuntimeError):
    """Raised when a GPU was requested but the environment cannot provide one."""


@dataclass(frozen=True)
class GpuProfile:
    os_devices: tuple[dict[str, Any], ...] = ()
    torch: dict[str, Any] | None = None
    cuda_available: bool = False
    usable: bool = False

    def describe(self) -> dict[str, Any]:
        return {
            "osDevices": [device.get("name") for device in self.os_devices],
            "torch": self.torch,
            "cudaAvailable": self.cuda_available,
            "usable": self.usable,
            "reason": self.reason(),
        }

    def reason(self) -> str:
        if not self.os_devices:
            return "the operating system reports no video controller"
        if self.torch is None or not self.torch.get("version"):
            detail = (self.torch or {}).get("error") or "not importable"
            return f"torch is not installed ({detail}); CPU path is the only option"
        if not self.torch.get("cudaBuild"):
            return f"torch {self.torch.get('version')} is a CPU build"
        if not self.cuda_available:
            return "torch has CUDA support but no device is visible"
        return "a CUDA device is available"


def _torch_facts() -> dict[str, Any] | None:
    """Facts from torch, obtained in a child process so a broken install cannot hurt us."""
    if shutil.which("python") is None and not hasattr(shutil, "which"):
        return None
    code = (
        "import json,sys\n"
        "out={'version':None,'cudaBuild':False,'devices':[],'error':None}\n"
        "try:\n"
        "    import torch\n"
        "    out['version']=getattr(torch,'__version__',None)\n"
        "    out['cudaBuild']=bool(getattr(torch.version,'cuda',None))\n"
        "    if out['cudaBuild'] and torch.cuda.is_available():\n"
        "        out['devices']=[torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())]\n"
        "except Exception as exc:\n"
        "    out['error']=type(exc).__name__+': '+str(exc)\n"
        "print(json.dumps(out))\n"
    )
    import sys

    try:
        completed = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=PROBE_TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:  # noqa: BLE001 - a probe failure is data
        _log.debug("suppressed exception at %s:%d: %s", __name__, 89, sys.exc_info()[1])
        return {"version": None, "cudaBuild": False, "devices": [], "error": f"{type(exc).__name__}: {exc}"}
    if completed.returncode != 0:
        return {"version": None, "cudaBuild": False, "devices": [], "error": (completed.stderr or "").strip()[-400:]}
    import json

    try:
        return json.loads(completed.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
        _log.debug("suppressed exception at %s:%d: %s", __name__, 97, sys.exc_info()[1])
        return {"version": None, "cudaBuild": False, "devices": [], "error": "unparseable probe output"}


def _host_devices() -> list[dict[str, Any]]:
    """Ask the host for video controllers, but never hang on a slow WMI query."""
    import threading

    box: dict[str, Any] = {}

    def work() -> None:
        try:
            from runtime.harness import hostinfo

            box["devices"] = list(hostinfo.describe().get("gpu") or ())
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            _log.debug("suppressed exception at %s:%d: %s", __name__, 112, sys.exc_info()[1])
            box["error"] = f"{type(exc).__name__}: {exc}"

    thread = threading.Thread(target=work, name="rf-gpu-probe", daemon=True)
    thread.start()
    thread.join(HOST_PROBE_TIMEOUT)
    if thread.is_alive():
        box["error"] = f"the host query did not answer within {HOST_PROBE_TIMEOUT}s"
    box.setdefault("devices", [])
    return box["devices"]


def probe_gpu(*, host: Mapping[str, Any] | None = None) -> GpuProfile:
    """Describe the GPU situation without trusting anything but real probes."""
    devices: tuple[dict[str, Any], ...] = ()
    if host is not None:
        devices = tuple(host.get("gpu") or ())
    else:
        devices = tuple(_host_devices())
    facts = _torch_facts()
    cuda = bool(facts and facts.get("cudaBuild") and facts.get("devices"))
    usable = bool(devices) and cuda
    return GpuProfile(os_devices=devices, torch=facts, cuda_available=cuda, usable=usable)


def choose_device(profile: GpuProfile, *, want_gpu: bool) -> dict[str, Any]:
    """Return ``{"device": ...}``; raise when a GPU was asked for and cannot be had."""
    if not want_gpu:
        return {"device": "cpu", "reason": "cpu was requested", "profile": profile.describe()}
    if profile.usable:
        return {"device": "cuda", "reason": profile.reason(), "profile": profile.describe()}
    raise GpuError(f"GPU was requested but is not available: {profile.reason()}")


__all__ = ["GpuError", "GpuProfile", "HOST_PROBE_TIMEOUT", "PROBE_TIMEOUT", "choose_device", "probe_gpu"]
