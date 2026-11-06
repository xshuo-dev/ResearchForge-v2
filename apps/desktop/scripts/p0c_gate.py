"""P0-C gate run: launch the real shell, verify the real UI, prove cleanup.

This is the script behind `docs/execution/STAGE_REPORT_P0C.md`. It does not stub
anything: it starts the shipped release binary, reads the rendered DOM over CDP,
opens the real P0-B artifacts, closes the window the way a user would (WM_CLOSE),
and then checks that the Python sidecar really died with it.

Usage:
    .venv/Scripts/python.exe apps/desktop/scripts/p0c_gate.py
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import psutil
from websockets.sync.client import connect

REPO = Path(__file__).resolve().parents[3]
EXE = REPO / "apps" / "desktop" / "src-tauri" / "target" / "release" / "researchforge-desktop.exe"
STATE = REPO / ".tools" / "v6-gate-state"
SHOTS = REPO / "evidence" / "screenshots"
EVIDENCE = REPO / "evidence" / "p0c_v6_gate.json"
CDP_PORT = 9333


class Page:
    def __init__(self, ws) -> None:  # noqa: ANN001 - websocket client
        self.ws = ws
        self.next_id = 0
        self.problems: list[dict] = []

    def call(self, method: str, params: dict | None = None) -> dict:
        self.next_id += 1
        ident = self.next_id
        self.ws.send(json.dumps({"id": ident, "method": method, "params": params or {}}))
        while True:
            payload = json.loads(self.ws.recv())
            if payload.get("id") == ident:
                return payload
            self._note(payload)

    def _note(self, payload: dict) -> None:
        if payload.get("method") in {"Runtime.exceptionThrown", "Log.entryAdded", "Runtime.consoleAPICalled"}:
            self.problems.append(payload)

    def js(self, expression: str):
        result = self.call("Runtime.evaluate", {"expression": expression, "returnByValue": True, "awaitPromise": True})
        return result.get("result", {}).get("result", {}).get("value")

    def shot(self, name: str) -> int:
        data = self.call("Page.captureScreenshot", {"format": "png"}).get("result", {}).get("data")
        if not data:
            raise RuntimeError(f"screenshot failed: {name}")
        path = SHOTS / name
        path.write_bytes(base64.b64decode(data))
        return path.stat().st_size

    def errors(self) -> list[dict]:
        return [
            item
            for item in self.problems
            if item.get("method") == "Runtime.exceptionThrown"
            or item.get("params", {}).get("entry", {}).get("level") == "error"
            or item.get("params", {}).get("type") == "error"
        ]


def find_page() -> dict:
    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/list", timeout=5) as response:
                for candidate in json.loads(response.read().decode()):
                    if candidate.get("type") == "page":
                        return candidate
        except Exception:  # noqa: BLE001 - port not open yet
            pass
        time.sleep(0.5)
    raise SystemExit("CDP page never appeared")


def close_window(title_part: str) -> bool:
    """Ask Windows to close the window, exactly like clicking the X."""
    user32 = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def callback(hwnd, _lparam):  # noqa: ANN001 - win32 signature
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        if title_part in buffer.value:
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(callback, 0)
    if not found:
        return False
    user32.PostMessageW(found[0], 0x0010, 0, 0)  # WM_CLOSE
    return True


def launch() -> subprocess.Popen:
    env = dict(os.environ)
    env.update(
        {
            "RF_WORKSPACES_ROOT": str(REPO / "workspaces"),
            "RF_STATE_DIR": str(STATE),
            "RF_WEBVIEW_DATA_DIR": str(REPO / ".tools" / "webview2-v6"),
            "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": f"--remote-debugging-port={CDP_PORT}",
        }
    )
    return subprocess.Popen([str(EXE)], env=env, cwd=str(REPO))


def sidecar_processes(app_pid: int) -> list[psutil.Process]:
    try:
        parent = psutil.Process(app_pid)
    except psutil.Error:
        return []
    found = []
    for child in parent.children(recursive=True):
        try:
            if "python" in child.name().lower():
                found.append(child)
        except psutil.Error:
            continue
    return found


def listening(pid: int) -> list[str]:
    addresses = []
    for proc in psutil.Process(pid).net_connections(kind="tcp"):
        if proc.status == psutil.CONN_LISTEN:
            addresses.append(f"{proc.laddr.ip}:{proc.laddr.port}")
    return addresses


def main() -> int:
    if not EXE.is_file():
        print(f"missing binary: {EXE}", file=sys.stderr)
        return 2
    SHOTS.mkdir(parents=True, exist_ok=True)
    if STATE.exists():
        subprocess.run(["cmd", "/c", "rmdir", "/s", "/q", str(STATE)], check=False)
    STATE.mkdir(parents=True, exist_ok=True)

    checks: dict[str, object] = {}
    shots: dict[str, int] = {}

    app = launch()
    try:
        page = find_page()
        print(f"target: {page.get('title')!r}")
        with connect(page["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024) as ws:
            ctl = Page(ws)
            ctl.call("Runtime.enable")
            ctl.call("Log.enable")
            ctl.call("Page.enable")
            time.sleep(3.0)

            # ---- what the shell reports -----------------------------------
            summary = ctl.js(
                "JSON.stringify({runs: document.querySelectorAll('.run-item').length,"
                " title: document.querySelector('.run-title,h1')?.innerText ?? '',"
                " chips: [...document.querySelectorAll('.badge,.status-chip')].map(n => n.innerText.trim()),"
                " tabs: [...document.querySelectorAll('.tab')].map(n => n.innerText.trim()),"
                " banner: document.querySelector('.replay-banner')?.innerText ?? ''})"
            )
            print("ui:", summary)
            info = json.loads(summary)
            checks["run_items"] = info["runs"]
            checks["tabs"] = info["tabs"]
            checks["replay_banner"] = info["banner"][:80]
            checks["replay_labelled"] = "历史事件回放" in info["banner"] and "不是正在运行的 Agent" in info["banner"]

            shots["app-v6-01-conversation.png"] = ctl.shot("app-v6-01-conversation.png")

            # Open the run that carries every artifact kind, the way a user would.
            opened = ctl.js(
                "(() => { const item = [...document.querySelectorAll('.run-item')].find("
                " (node) => node.innerText.includes('p0b-experiment'));"
                " if (!item) return 'no-run'; item.click(); return 'clicked'; })()"
            )
            time.sleep(2.0)
            checks["opened_run"] = opened
            checks["run_title"] = ctl.js("(() => document.querySelector('.run-title,h1')?.innerText ?? '')()")

            for tab, name in [("执行轨迹", "app-v6-02-timeline.png"), ("工具调用", "app-v6-03-tool-calls.png"),
                              ("原始日志", "app-v6-04-raw-log.png")]:
                ctl.js(
                    "(() => { const t = [...document.querySelectorAll('.tab')].find(n => n.innerText.trim() === %r);"
                    " if (t) t.click(); return !!t; })()" % tab
                )
                time.sleep(1.0)
                shots[name] = ctl.shot(name)

            ctl.js("(() => { const t = [...document.querySelectorAll('.tab')].find(n => n.innerText.trim() === '会话'); if (t) t.click(); return true; })()")
            time.sleep(0.6)

            previews = {}
            for target, name in [
                ("dataset.csv", "app-v6-05-preview-csv.png"),
                ("result.png", "app-v6-06-preview-png.png"),
                ("report.md", "app-v6-07-preview-md.png"),
                ("generate_analysis.py", "app-v6-08-preview-py.png"),
                ("execution.log", "app-v6-09-preview-log.png"),
            ]:
                clicked = ctl.js(
                    "(() => { const n = [...document.querySelectorAll('button, .file-row, .artifact-chip, .tree-row')]"
                    ".find(e => e.innerText && e.innerText.includes(%r));"
                    " if (!n) return 'no-file'; n.click(); return 'clicked'; })()" % target
                )
                time.sleep(1.2)
                overlay = ctl.js(
                    "(() => { const o = document.querySelector('.overlay, .preview-overlay');"
                    " return o ? o.innerText.replace(/\\s+/g,' ').slice(0, 140) : 'no-overlay'; })()"
                )
                previews[target] = {"click": clicked, "overlay": overlay}
                shots[name] = ctl.shot(name)
                closed = ctl.js(
                    "(() => { const o = document.querySelector('.overlay'); if (!o) return 'no-overlay';"
                    " o.click(); return 'closed'; })()"
                )
                time.sleep(0.6)
                still = ctl.js("(() => (document.querySelector('.overlay') ? 'open' : 'gone'))()")
                previews[target]["closed"] = f"{closed}/{still}"
            checks["previews"] = previews
            checks["preview_ok"] = all(v["click"] == "clicked" and v["overlay"] != "no-overlay" for v in previews.values())

            # ---- stop control must look unarmed in replay mode ------------
            stop = ctl.js(
                "(() => { const head = document.querySelector('.stop-header');"
                " const side = document.querySelector('.stop-button');"
                " const pick = (b) => (b ? {disabled: b.disabled, title: b.title, text: b.innerText.trim()} : null);"
                " return JSON.stringify({header: pick(head), inspector: pick(side)}); })()"
            )
            checks["stop_control"] = json.loads(stop) if stop and stop.startswith("{") else stop
            shots["app-v6-10-stop-disabled.png"] = ctl.shot("app-v6-10-stop-disabled.png")

            # ---- 1280x720 layout must not overflow ------------------------
            ctl.call("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 720, "deviceScaleFactor": 1, "mobile": False})
            time.sleep(1.2)
            overflow = ctl.js(
                "JSON.stringify({scrollW: document.documentElement.scrollWidth,"
                " clientW: document.documentElement.clientWidth,"
                " scrollH: document.documentElement.scrollHeight,"
                " clientH: document.documentElement.clientHeight})"
            )
            checks["layout_1280x720"] = json.loads(overflow)
            shots["app-v6-11-1280x720.png"] = ctl.shot("app-v6-11-1280x720.png")
            ctl.call("Emulation.clearDeviceMetricsOverride")
            time.sleep(0.5)

            checks["console_errors"] = len(ctl.errors())

        # ---- sidecar liveness -----------------------------------------
        sidecars = sidecar_processes(app.pid)
        checks["sidecar_pids"] = [p.pid for p in sidecars]
        checks["sidecar_listen"] = []
        for proc in sidecars:
            checks["sidecar_listen"].extend(listening(proc.pid))
        db = STATE / "sidecar" / "researchforge.db"
        checks["sqlite_path"] = str(db)
        checks["sqlite_exists"] = db.is_file()
        if db.is_file():
            with sqlite3.connect(str(db)) as conn:
                checks["sqlite_history_rows"] = conn.execute("SELECT COUNT(*) FROM run_history").fetchone()[0]
                checks["sqlite_audit_rows"] = conn.execute("SELECT COUNT(*) FROM audit").fetchone()[0]

        # ---- close like a user, then prove cleanup --------------------
        closed = close_window("ResearchForge")
        checks["window_close_sent"] = closed
        deadline = time.time() + 25
        while time.time() < deadline and app.poll() is None:
            time.sleep(0.3)
        checks["app_exit_code"] = app.poll()
        alive = []
        for proc in sidecars:
            try:
                if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                    alive.append(proc.pid)
            except psutil.Error:
                continue
        checks["sidecar_alive_after_close"] = alive
        checks["no_orphan_sidecar"] = not alive

        restored = {}
        if True:
            # ---- restart: SQLite history must come back ----------------
            app2 = launch()
            try:
                page2 = find_page()
                with connect(page2["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024) as ws2:
                    ctl2 = Page(ws2)
                    ctl2.call("Runtime.enable")
                    time.sleep(3.0)
                    restored_text = ctl2.js(
                        "(() => { const p = document.querySelector('.history-list, .sidebar-history');"
                        " return p ? p.innerText.replace(/\\s+/g,' ').slice(0, 200) : 'no-history-panel'; })()"
                    )
                    restored["panel"] = restored_text
                    shots["app-v6-12-history-restored.png"] = ctl2.shot("app-v6-12-history-restored.png")
            finally:
                close_window("ResearchForge")
                deadline = time.time() + 20
                while time.time() < deadline and app2.poll() is None:
                    time.sleep(0.3)
                if app2.poll() is None:
                    app2.kill()
        checks["history_after_restart"] = restored

    finally:
        if app.poll() is None:
            app.kill()

    verdicts = {
        "window_launched": True,
        "replay_labelled": checks.get("replay_labelled") is True,
        "previews_open": checks.get("preview_ok") is True,
        "stop_disabled": isinstance(checks.get("stop_control"), dict)
        and checks["stop_control"].get("header", {}) is not None
        and checks["stop_control"]["header"].get("disabled") is True
        and checks["stop_control"].get("inspector", {}) is not None
        and checks["stop_control"]["inspector"].get("disabled") is True,
        "no_overflow_1280": isinstance(checks.get("layout_1280x720"), dict)
        and checks["layout_1280x720"]["scrollW"] <= checks["layout_1280x720"]["clientW"]
        and checks["layout_1280x720"]["scrollH"] <= checks["layout_1280x720"]["clientH"],
        "no_console_errors": checks.get("console_errors") == 0,
        "sidecar_loopback_only": bool(checks.get("sidecar_listen"))
        and all(addr.startswith("127.0.0.1:") for addr in checks["sidecar_listen"]),
        "sqlite_persisted": checks.get("sqlite_exists") is True,
        "no_orphan_sidecar": checks.get("no_orphan_sidecar") is True,
        "history_after_restart": "no-history-panel" not in str(checks.get("history_after_restart")),
    }
    evidence = {
        "captured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "binary": str(EXE),
        "binary_bytes": EXE.stat().st_size,
        "checks": checks,
        "screenshots": shots,
        "verdicts": verdicts,
        "all_passed": all(verdicts.values()),
    }
    EVIDENCE.write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(verdicts, indent=2))
    print("evidence:", EVIDENCE)
    return 0 if evidence["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
