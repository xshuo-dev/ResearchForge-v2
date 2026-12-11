#!/usr/bin/env python3
"""P0-A environment probe.

Read-only. Writes a machine-readable JSON snapshot to evidence/ plus a short
console summary. Deliberately avoids modifying any system-level configuration.

Runs commands through subprocess with explicit timeouts so a hung toolchain
probe can never block the audit.
"""
from __future__ import annotations

import ctypes
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence" / "p0a_environment.json"


def run(cmd: list[str], timeout: int = 60) -> dict:
    """Run one probe command and capture outcome as evidence.

    IMPORTANT: capture is done via temporary FILE redirection, never
    subprocess.PIPE. Under the DSH workspace-write sandbox the probe process
    runs at Low integrity, where CreatePipe() fails with WinError 5. File
    redirection is permitted, so it is the only reliable capture channel here.
    """
    exe = shutil.which(cmd[0])
    if exe is None:
        return {"cmd": cmd, "found": False, "error": "executable not on PATH"}

    import tempfile

    out_path = Path(tempfile.mkstemp(prefix="p0a_", suffix=".log")[1])
    err_path = Path(tempfile.mkstemp(prefix="p0a_", suffix=".err")[1])
    try:
        with out_path.open("w", encoding="utf-8", errors="replace") as fo, err_path.open(
            "w", encoding="utf-8", errors="replace"
        ) as fe:
            rc = subprocess.run([exe, *cmd[1:]], stdout=fo, stderr=fe, stdin=subprocess.DEVNULL, timeout=timeout).returncode
        return {
            "cmd": cmd,
            "found": True,
            "resolved": exe,
            "returncode": rc,
            "stdout": out_path.read_text(encoding="utf-8", errors="replace").strip()[:4000],
            "stderr": err_path.read_text(encoding="utf-8", errors="replace").strip()[:2000],
        }
    except subprocess.TimeoutExpired:
        return {"cmd": cmd, "found": True, "resolved": exe, "error": "timeout"}
    except Exception as exc:  # noqa: BLE001 - evidence capture wants the raw failure
        return {"cmd": cmd, "found": True, "resolved": exe, "error": f"{type(exc).__name__}: {exc}"}
    finally:
        for p in (out_path, err_path):
            try:
                p.unlink()
            except OSError:
                pass


def windows_build() -> dict:
    """Win32 build number straight from the OS, no WMI (WMI is denied in sandbox)."""
    try:
        ntdll = ctypes.windll.ntdll  # type: ignore[attr-defined]
        ver = wintypes_osversion = None
        class RTL_OSVERSIONINFOW(ctypes.Structure):
            _fields_ = [
                ("dwOSVersionInfoSize", ctypes.c_ulong),
                ("dwMajorVersion", ctypes.c_ulong),
                ("dwMinorVersion", ctypes.c_ulong),
                ("dwBuildNumber", ctypes.c_ulong),
                ("dwPlatformId", ctypes.c_ulong),
                ("szCSDVersion", ctypes.c_wchar * 128),
            ]

        info = RTL_OSVERSIONINFOW()
        info.dwOSVersionInfoSize = ctypes.sizeof(info)
        rc = ntdll.RtlGetVersion(ctypes.byref(info))
        return {
            "rtl_get_version_rc": rc,
            "major": info.dwMajorVersion,
            "minor": info.dwMinorVersion,
            "build": info.dwBuildNumber,
            "platform_id": info.dwPlatformId,
            "csd": info.szCSDVersion,
        }
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        return {"error": f"{type(exc).__name__}: {exc}"}


def memory_gb() -> dict:
    """Physical memory via GlobalMemoryStatusEx (no WMI dependency)."""
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    stat = MEMORYSTATUSEX()
    stat.dwLength = ctypes.sizeof(stat)
    try:
        ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        return {"error": f"{type(exc).__name__}: {exc}"}
    if not ok:
        return {"error": "GlobalMemoryStatusEx returned 0"}
    gb = 1024 ** 3
    return {
        "total_phys_gb": round(stat.ullTotalPhys / gb, 2),
        "avail_phys_gb": round(stat.ullAvailPhys / gb, 2),
        "memory_load_pct": stat.dwMemoryLoad,
        "total_pagefile_gb": round(stat.ullTotalPageFile / gb, 2),
    }


def disk_free() -> dict:
    out = {}
    for drive in ["C:\\", "D:\\", "E:\\", "F:\\"]:
        if os.path.exists(drive):
            try:
                usage = shutil.disk_usage(drive)
                out[drive] = {
                    "total_gb": round(usage.total / 1024 ** 3, 2),
                    "free_gb": round(usage.free / 1024 ** 3, 2),
                    "used_pct": round(100 * usage.used / usage.total, 2),
                }
            except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
                out[drive] = {"error": f"{type(exc).__name__}: {exc}"}
    return out


def tls_probe() -> dict:
    """Prove whether Python's own TLS stack can reach the endpoints we need.

    curl/schannel is known-broken inside the DSH sandbox; this records the
    Python path separately because the SDK will use it.
    """
    import urllib.error
    import urllib.request

    results = {}
    targets = {
        "pypi_simple_openhands_sdk": "https://pypi.org/simple/openhands-sdk/",
        "pypi_json_openhands_sdk": "https://pypi.org/pypi/openhands-sdk/json",
        "deepseek_api_root": "https://api.deepseek.com/",
        "npm_registry": "https://registry.npmjs.org/",
    }
    for name, url in targets.items():
        try:
            with urllib.request.urlopen(url, timeout=25) as resp:
                results[name] = {"url": url, "status": resp.status}
        except urllib.error.HTTPError as exc:
            # An HTTP error still proves TLS + DNS + routing worked.
            results[name] = {"url": url, "status": exc.code, "tls_ok": True, "note": "http error response received"}
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            results[name] = {"url": url, "error": f"{type(exc).__name__}: {exc}"}
    return results


def sandbox_probe() -> dict:
    """Record the process confinement that shapes every later test.

    The DSH sandbox runs child processes at Low mandatory integrity level
    (S-1-16-4096). Several ordinary Windows capabilities are therefore denied
    *before* ResearchForge code is even involved. This must be measured, not
    assumed, because it determines whether a later failure belongs to our
    product or to the audit sandbox.
    """
    import tempfile

    probes: dict[str, object] = {}

    # 1. Anonymous pipe creation.
    try:
        r, w = os.pipe()
        os.close(r)
        os.close(w)
        probes["anonymous_pipe"] = {"ok": True}
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        probes["anonymous_pipe"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    # 2. subprocess.PIPE capture.
    try:
        import subprocess as sp

        out = sp.run([sys.executable, "-c", "print(42)"], capture_output=True, text=True, timeout=60)
        probes["subprocess_pipe_capture"] = {"ok": True, "stdout": out.stdout.strip()}
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        probes["subprocess_pipe_capture"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    # 3. subprocess with file-redirection capture (the fallback channel).
    try:
        import subprocess as sp

        fd, tmp_name = tempfile.mkstemp(prefix="p0a_pipe_", suffix=".log")
        os.close(fd)  # mkstemp leaves the descriptor open; close before reopening
        tmp = Path(tmp_name)
        with tmp.open("w", encoding="utf-8") as fh:
            rc = sp.run([sys.executable, "-c", "print(42)"], stdout=fh, stderr=sp.STDOUT, timeout=60).returncode
        probes["subprocess_file_redirect"] = {"ok": True, "returncode": rc, "stdout": tmp.read_text().strip()}
        tmp.unlink(missing_ok=True)
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        probes["subprocess_file_redirect"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    # 4. Integrity level / token facts via whoami (already shell-runnable).
    probes["whoami_all"] = run(["whoami", "/all"], timeout=60)
    probes["whoami_user"] = run(["whoami", "/user"], timeout=60)
    return probes


def main() -> int:
    snapshot = {
        "probe": "P0-A environment snapshot",
        "generated_at_local": __import__("datetime").datetime.now().astimezone().isoformat(),
        "platform": {
            "sys_platform": sys.platform,
            "machine": platform.machine(),
            "processor": platform.processor(),
            "python_executable": sys.executable,
            "python_version": sys.version,
            "python_version_info": list(sys.version_info),
            "env_NUMBER_OF_PROCESSORS": os.environ.get("NUMBER_OF_PROCESSORS"),
        },
        "windows": windows_build(),
        "memory": memory_gb(),
        "disk": disk_free(),
        "toolchain": {
            "python_launcher": run(["py", "-0p"]),
            "python_default": run(["python", "--version"]),
            "python3": run(["python3", "--version"]),
            "uv": run(["uv", "--version"]),
            "node": run(["node", "--version"]),
            "npm": run(["npm", "--version"]),
            "pnpm": run(["pnpm", "--version"]),
            "git": run(["git", "--version"]),
            "rustc": run(["rustc", "--version"]),
            "cargo": run(["cargo", "--version"]),
            "rustup": run(["rustup", "--version"]),
            "cargo_tauri": run(["cargo", "tauri", "--version"]),
            "tauri": run(["tauri", "--version"]),
            "curl": run(["curl", "--version"]),
        },
        "tls": tls_probe(),
        "sandbox": sandbox_probe(),
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps({
        "written": str(OUT),
        "windows": snapshot["windows"],
        "memory": snapshot["memory"],
        "tls": {k: v.get("status", v.get("error")) for k, v in snapshot["tls"].items()},
        "sandbox": {
            "anonymous_pipe_ok": snapshot["sandbox"]["anonymous_pipe"].get("ok"),
            "subprocess_pipe_ok": snapshot["sandbox"]["subprocess_pipe_capture"].get("ok"),
            "subprocess_file_redirect_ok": snapshot["sandbox"]["subprocess_file_redirect"].get("ok"),
        },
        "toolchain": {
            k: (v.get("stdout") or v.get("error") or "").splitlines()[:1]
            for k, v in snapshot["toolchain"].items()
        },
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
