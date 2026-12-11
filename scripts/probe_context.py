"""Capture which sandbox context this process runs in (integrity level + pipe rights)."""

import json
import os
import subprocess
import sys
from pathlib import Path


def integrity() -> dict:
    import ctypes
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    TOKEN_QUERY = 0x0008
    TokenIntegrityLevel = 25

    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(
        kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)
    ):
        return {"error": f"OpenProcessToken failed: {ctypes.get_last_error()}"}

    size = wintypes.DWORD(0)
    advapi32.GetTokenInformation(token, TokenIntegrityLevel, None, 0, ctypes.byref(size))
    buf = ctypes.create_string_buffer(size.value)
    if not advapi32.GetTokenInformation(
        token, TokenIntegrityLevel, buf, size, ctypes.byref(size)
    ):
        return {"error": f"GetTokenInformation failed: {ctypes.get_last_error()}"}

    class SID_AND_ATTRIBUTES(ctypes.Structure):
        _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]

    saa = ctypes.cast(buf, ctypes.POINTER(SID_AND_ATTRIBUTES)).contents
    sid = saa.Sid

    count = advapi32.GetSidSubAuthorityCount(sid)
    sub_count = ctypes.cast(count, ctypes.POINTER(ctypes.c_ubyte)).contents.value
    last = advapi32.GetSidSubAuthority(sid, sub_count - 1)
    rid = ctypes.cast(last, ctypes.POINTER(wintypes.DWORD)).contents.value
    names = {
        0x0000: "Untrusted",
        0x1000: "Low",
        0x2000: "Medium",
        0x2100: "MediumPlus",
        0x3000: "High",
        0x4000: "System",
    }
    return {"integrity_rid": hex(rid), "integrity": names.get(rid, f"0x{rid:x}")}


def pipe_probe() -> dict:
    out = {"os_pipe": None, "subprocess_capture": None, "subprocess_pipe_error": None}
    try:
        r, w = os.pipe()
        os.close(r)
        os.close(w)
        out["os_pipe"] = "ok"
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        out["os_pipe"] = f"{type(exc).__name__}: {exc}"
    try:
        res = subprocess.run(
            ["cmd", "/c", "echo PROBE"], capture_output=True, text=True, timeout=30
        )
        out["subprocess_capture"] = f"rc={res.returncode} stdout={res.stdout.strip()!r}"
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        out["subprocess_pipe_error"] = f"{type(exc).__name__}: {exc}"
    return out


def main() -> int:
    report = {
        "executor_context": os.environ.get("RESEARCHFORGE_CONTEXT", "unknown"),
        "argv": sys.argv,
        "executable": sys.executable,
        "cwd": os.getcwd(),
        **integrity(),
        **pipe_probe(),
    }
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("evidence/p0a_probe_context.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
