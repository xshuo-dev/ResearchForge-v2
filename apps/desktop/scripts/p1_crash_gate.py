"""Windows desktop integration: a killed host must not leave anything running.

The gate drives the shipped release binary over the WebView2 DevTools protocol,
starts a long local task through the real sidecar, then kills the host without a
close message. The parent watchdog inside the sidecar has to notice, stop the run
and take the whole tree down (SEC-03).

It intentionally reuses the CDP helpers from ``p1_live_gate.py`` instead of
copying them, so both gates always talk to the app the same way.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

import psutil
import websockets.sync.client

sys.path.insert(0, str(Path(__file__).resolve().parent))

from p1_live_gate import Page, target_for, wait_for  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
EXE = REPO / "apps" / "desktop" / "src-tauri" / "target" / "release" / "researchforge-desktop.exe"
STATE = REPO / ".tools" / "p1-crash-state"
PROJECTS = REPO / ".tools" / "p1-crash-projects"
PORT = 9413
FRAGMENT = "time.sleep(600)"


def wait_window(title_part: str, timeout: float = 90.0) -> int:
    user32 = ctypes.windll.user32
    deadline = time.time() + timeout
    while time.time() < deadline:
        found: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def callback(hwnd, _param):
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buffer = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buffer, length + 1)
                if title_part in buffer.value:
                    found.append(int(hwnd))
            return True

        user32.EnumWindows(callback, 0)
        if found:
            return found[0]
        time.sleep(0.4)
    raise TimeoutError("the desktop window never appeared")


def pids_matching(fragment: str) -> list[int]:
    found = []
    for proc in psutil.process_iter(["name", "cmdline"]):
        try:
            if not (proc.info.get("name") or "").lower().startswith("python"):
                continue
            if fragment in " ".join(proc.info.get("cmdline") or []):
                found.append(proc.pid)
        except psutil.Error:
            continue
    return found


def find_sidecar(app_pid: int, timeout: float = 30.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            for child in psutil.Process(app_pid).children(recursive=True):
                if "runtime.sidecar" in " ".join(child.cmdline()):
                    return child
        except psutil.Error:
            pass
        time.sleep(0.4)
    return None


def set_value(page, selector: str, value: str) -> None:
    page.js(
        "(() => { const el = document.querySelector(" + json.dumps(selector) + ");"
        " if (!el) return false;"
        " const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;"
        " setter.call(el, " + json.dumps(value) + ");"
        " el.dispatchEvent(new Event('input', { bubbles: true })); return true; })()"
    )


def click_match(page, selector: str, needle: str) -> bool:
    return bool(
        page.js(
            "(() => { const nodes = [...document.querySelectorAll(" + json.dumps(selector) + ")];"
            " const hit = nodes.find((n) => (n.textContent || '').includes(" + json.dumps(needle) + "));"
            " if (!hit) return false; hit.click(); return true; })()"
        )
    )


def main() -> int:
    if not EXE.exists():
        print(f"missing binary: {EXE}")
        return 2
    for path in (STATE, PROJECTS):
        path.mkdir(parents=True, exist_ok=True)
    for proc in psutil.process_iter(["name"]):
        if proc.info.get("name") == "researchforge-desktop.exe":
            try:
                proc.kill()
            except psutil.Error:
                pass
    env = os.environ.copy()
    env.update(
        {
            "RF_WORKSPACES_ROOT": str(REPO / "workspaces"),
            "RF_STATE_DIR": str(STATE),
            "RF_PROJECTS_ROOT": str(PROJECTS),
            "RF_WEBVIEW_DATA_DIR": str(REPO / ".tools" / "webview2-crash"),
            "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": f"--remote-debugging-port={PORT}",
        }
    )
    app = subprocess.Popen([str(EXE)], env=env, cwd=str(REPO))
    evidence: dict = {"started": True}
    ok = False
    ws = None
    try:
        evidence["window_handle"] = wait_window("ResearchForge")
        sidecar = find_sidecar(app.pid)
        assert sidecar is not None, "the sidecar did not start"
        evidence["sidecar_pid"] = sidecar.pid

        target = target_for(PORT)
        ws = websockets.sync.client.connect(target["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024)
        page = Page(ws, {}, [1])
        page.call("Runtime.enable")
        page.call("Page.enable")
        page.call("Log.enable")
        wait_for(lambda: page.js("!!document.querySelector('.app-shell')"), what="workbench shell")
        evidence["opened_panel"] = click_match(page, ".ghost-button", "本地执行")
        wait_for(lambda: page.js("!!document.querySelector('.live-overlay')"), what="live panel")
        wait_for(lambda: page.js("!!document.querySelector('.live-host dd')"), 60, what="host facts")
        before = int(page.js("document.querySelectorAll('.live-form select option').length") or 0)
        set_value(page, ".live-form .live-row input", f"Crash Gate {int(time.time())}")
        evidence["created_project"] = click_match(page, ".live-form button", "新建项目")
        wait_for(
            lambda: int(page.js("document.querySelectorAll('.live-form select option').length") or 0) > before,
            60,
            what="a new project option",
        )
        set_value(page, ".live-form label input", 'python -c "import time; time.sleep(600)"')
        wait_for(
            lambda: page.js("(document.querySelector('.live-form .primary-button') || {}).disabled === false"),
            30,
            what="an enabled start button",
        )
        evidence["started_task"] = click_match(page, ".live-form button", "启动本地任务")
        wait_for(lambda: page.js("!!document.querySelector('.live-event')"), 60, what="first event")

        deadline = time.time() + 60
        while time.time() < deadline and not pids_matching(FRAGMENT):
            time.sleep(0.5)
        evidence["watched_pids"] = pids_matching(FRAGMENT)
        assert evidence["watched_pids"], "the task never started"

        app.kill()
        app.wait(timeout=15)
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                if not sidecar.is_running() or sidecar.status() == psutil.STATUS_ZOMBIE:
                    break
            except psutil.Error:
                break
            time.sleep(0.5)
        try:
            alive = sidecar.is_running() and sidecar.status() != psutil.STATUS_ZOMBIE
        except psutil.Error:
            alive = False
        evidence["sidecar_alive_after_kill"] = bool(alive)

        deadline = time.time() + 25
        leftovers = pids_matching(FRAGMENT)
        while time.time() < deadline and leftovers:
            time.sleep(0.5)
            leftovers = pids_matching(FRAGMENT)
        evidence["orphan_task_pids"] = leftovers
        ok = not evidence["sidecar_alive_after_kill"] and not leftovers
        evidence["ok"] = ok
    except Exception as error:  # noqa: BLE001 - the gate reports, it never hides
        evidence["error"] = f"{type(error).__name__}: {error}"
        evidence["ok"] = False
    finally:
        if ws is not None:
            try:
                ws.close()
            except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
                pass
        if app.poll() is None:
            app.kill()
        for pid in pids_matching(FRAGMENT):
            try:
                psutil.Process(pid).kill()
            except psutil.Error:
                pass
    out = REPO / "evidence" / "p1_crash_gate.json"
    out.write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(evidence, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
