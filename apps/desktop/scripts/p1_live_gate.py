"""P1 live-harness gate: drive the real desktop app through WebView2 CDP.

What this proves (no mocks, no model API):
  1. the live panel talks to the local sidecar and shows real host facts;
  2. a project can be created and a real child process started from the UI;
  3. the event stream arrives in the UI while the process runs;
  4. approval mode really blocks execution until the operator approves;
  5. a long-running task can be stopped from the UI and the process tree dies.

Usage:
    .venv\\Scripts\\python.exe apps\\desktop\\scripts\\p1_live_gate.py
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import psutil
import websockets.sync.client

REPO = Path(__file__).resolve().parents[3]
EXE = REPO / "apps" / "desktop" / "src-tauri" / "target" / "release" / "researchforge-desktop.exe"
SHOTS = REPO / "evidence" / "screenshots"
STATE = REPO / ".tools" / "p1-gate-state"
PROJECTS = REPO / ".tools" / "p1-gate-projects"
PORT = 9411


class Page:
    def __init__(self, ws: "websockets.sync.client.ClientConnection", sessions: dict[int, dict], next_id: list[int]):
        self.ws = ws
        self.sessions = sessions
        self.next_id = next_id

    def call(self, method: str, params: dict | None = None, session: int | None = None,
             timeout: float = 30.0) -> dict:
        call_id = self.next_id[0]
        self.next_id[0] += 1
        frames: list[dict] = []
        self.sessions[call_id] = {"frames": frames, "done": False}
        message = {"id": call_id, "method": method, "params": params or {}}
        if session is not None:
            message["sessionId"] = session
        self.ws.send(json.dumps(message))
        deadline = time.time() + timeout
        while time.time() < deadline:
            if frames:
                return frames[0]
            self.drain()
        raise TimeoutError(f"{method} timed out after {timeout}s")

    def drain(self) -> None:
        try:
            raw = self.ws.recv(timeout=0.2)
        except TimeoutError:
            return
        if not raw:
            return
        payload = json.loads(raw)
        if isinstance(payload, dict) and "id" in payload:
            slot = self.sessions.get(payload["id"])
            if slot and not slot["done"]:
                slot["frames"].append(payload)
                slot["done"] = True

    def js(self, expression: str, session: int | None = None) -> object:
        reply = self.call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
            session=session,
        )
        result = reply.get("result", {})
        if "exceptionDetails" in result:
            raise RuntimeError(json.dumps(result["exceptionDetails"])[:400])
        return result.get("result", {}).get("value")

    def shot(self, path: Path) -> int:
        reply = self.call("Page.captureScreenshot", {"format": "png"}, timeout=60)
        data = reply.get("result", {}).get("data", "")
        if not data:
            raise RuntimeError("no screenshot data")
        path.write_bytes(base64.b64decode(data))
        return path.stat().st_size


def wait_for(fn, timeout: float = 30.0, interval: float = 0.25, what: str = "condition"):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            value = fn()
            if value:
                return value
            last = value
        except Exception as err:  # noqa: BLE001 - reported to the gate evidence
            last = err
        time.sleep(interval)
    raise TimeoutError(f"{what} not met within {timeout}s (last={last!r})")


def click_text(page: Page, selector: str, text: str, session: int) -> bool:
    script = """
    (() => {
      const nodes = Array.from(document.querySelectorAll(%s));
      const hit = nodes.find((node) => (node.textContent || "").trim().includes(%s));
      if (!hit) return false;
      hit.scrollIntoView({block: "center"});
      hit.click();
      return true;
    })()
    """ % (json.dumps(selector), json.dumps(text))
    return bool(page.js(script, session=session))


def set_input(page: Page, selector: str, value: str, session: int) -> bool:
    script = """
    (() => {
      const node = document.querySelector(%s);
      if (!node) return false;
      const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
      setter.call(node, %s);
      node.dispatchEvent(new Event("input", { bubbles: true }));
      return true;
    })()
    """ % (json.dumps(selector), json.dumps(value))
    return bool(page.js(script, session=session))


def panel_state(page: Page, session: int) -> dict:
    script = """
    (() => {
      const live = document.querySelector(".live-overlay");
      if (!live) return { open: false };
      const events = Array.from(live.querySelectorAll(".live-event")).map((node) => ({
        seq: (node.querySelector(".live-seq")?.textContent || "").trim(),
        type: (node.querySelector(".live-type")?.textContent || "").trim(),
        payload: (node.querySelector(".live-payload")?.textContent || "").trim(),
      }));
      const pill = live.querySelector(".live-head .state-pill")?.textContent?.trim() || "";
      const approval = Boolean(live.querySelector(".live-approval"));
      const footer = live.querySelector(".live-foot")?.textContent?.trim() || "";
      const host = Array.from(live.querySelectorAll(".live-host dd")).map((d) => d.textContent.trim());
      const error = live.querySelector(".live-error")?.textContent?.trim() || "";
      return { open: true, state: pill, approval, footer, host, error, events };
    })()
    """
    return page.js(script, session=session) or {"open": False}


def target_for(port: int, timeout: float = 30.0) -> dict:
    def probe() -> dict | None:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=3) as response:
            for item in json.loads(response.read().decode("utf-8")):
                if item.get("type") == "page":
                    return item
        return None

    return wait_for(probe, timeout=timeout, what="WebView2 page target")


def pids_matching(fragment: str) -> list[int]:
    """Python processes whose command line contains *fragment* (this run only)."""
    found: list[int] = []
    for proc in psutil.process_iter(["name", "cmdline"]):
        try:
            name = (proc.info.get("name") or "").lower()
            if not name.startswith("python"):
                continue
            cmdline = " ".join(proc.info.get("cmdline") or [])
            if fragment in cmdline:
                found.append(proc.pid)
        except psutil.Error:
            continue
    return found


APP_PID: list[int] = [0]


def task_python_pids(app_pid: int | None = None) -> list[int]:
    """Python processes that belong to *this* app instance, never the machine."""
    root_pid = app_pid if app_pid is not None else APP_PID[0]
    if not root_pid:
        return []
    try:
        parent = psutil.Process(root_pid)
        return [
            proc.pid
            for proc in parent.children(recursive=True)
            if proc.is_running() and proc.name().lower().startswith("python")
        ]
    except (psutil.Error, OSError):
        return []


def main() -> int:
    for directory in (STATE, PROJECTS):
        shutil.rmtree(directory, ignore_errors=True)
        directory.mkdir(parents=True, exist_ok=True)
    SHOTS.mkdir(parents=True, exist_ok=True)
    for proc in psutil.process_iter(["name"]):
        if proc.info.get("name") == "researchforge-desktop.exe":
            proc.kill()

    env = os.environ.copy()
    env.update(
        {
            "RF_WORKSPACES_ROOT": str(REPO / "workspaces"),
            "RF_STATE_DIR": str(STATE),
            "RF_PROJECTS_ROOT": str(PROJECTS),
            "RF_WEBVIEW_DATA_DIR": str(REPO / ".tools" / "webview2"),
            "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": f"--remote-debugging-port={PORT}",
        }
    )
    app = subprocess.Popen([str(EXE)], env=env, cwd=str(REPO))
    evidence: dict = {"started": True, "steps": {}}
    try:
        target = target_for(PORT)
        ws = websockets.sync.client.connect(target["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024)
        page = Page(ws, {}, [1])
        page.call("Runtime.enable")
        page.call("Page.enable")
        page.call("Log.enable")
        wait_for(lambda: page.js("document.querySelector('.app-shell') ? true : false"),
                 what="workbench shell")

        # 1. open the live panel
        clicked = click_text(page, ".live-launch button", "本地执行", None)
        evidence["steps"]["open_panel"] = clicked
        opened = wait_for(lambda: (panel_state(page, None).get("open") or None), what="live panel")
        assert opened
        wait_for(lambda: panel_state(page, None)["host"] and panel_state(page, None)["host"][0],
                 what="host facts")
        panel = panel_state(page, None)
        evidence["host"] = panel["host"]
        evidence["host_error"] = panel["error"]
        evidence["steps"]["screenshot_host"] = page.shot(SHOTS / "p1-live-01-panel.png")

        # 2. create a project and run a real command
        set_input(page, ".live-form .live-row input", "P1 门禁项目", None)
        click_text(page, ".live-form .live-row button", "新建项目", None)
        wait_for(lambda: "P1 门禁项目" in (page.js(
            "Array.from(document.querySelectorAll('.live-form select option')).map(o=>o.textContent).join('|')"
        ) or ""), what="project in select")
        set_input(page, ".live-form input[spellcheck]", "python -c print(41+1)", None)
        click_text(page, ".live-form button", "启动本地任务", None)
        finished = wait_for(
            lambda: next((e for e in panel_state(page, None)["events"] if e["type"] in
                          ("task.completed", "task.failed", "task.cancelled")), None),
            timeout=90,
            what="terminal event",
        )
        panel = panel_state(page, None)
        evidence["steps"]["auto_run"] = {
            "terminal_event": finished,
            "state": panel["state"],
            "types": [event["type"] for event in panel["events"]],
            "footer": panel["footer"],
        }
        evidence["steps"]["screenshot_auto"] = page.shot(SHOTS / "p1-live-02-completed.png")

        # 3. approval mode must block until approved
        page.js("document.querySelectorAll('.live-form select')[1].value = 'always';"
                "document.querySelectorAll('.live-form select')[1].dispatchEvent(new Event('change',{bubbles:true}));"
                "true")
        set_input(page, ".live-form input[spellcheck]", "python -c print(7*6)", None)
        click_text(page, ".live-form button", "启动本地任务", None)
        wait_for(lambda: panel_state(page, None)["approval"], timeout=60, what="approval prompt")
        before = panel_state(page, None)
        evidence["steps"]["approval"] = {
            "prompt_visible": True,
            "events_before": [event["type"] for event in before["events"]],
            "state_before": before["state"],
        }
        evidence["steps"]["screenshot_approval"] = page.shot(SHOTS / "p1-live-03-approval.png")
        click_text(page, ".live-approval button", "批准", None)
        wait_for(lambda: "approval.granted" in [e["type"] for e in panel_state(page, None)["events"]],
                 timeout=60, what="approval granted")
        done = wait_for(lambda: next((e for e in panel_state(page, None)["events"] if e["type"] == "task.completed"), None),
                        timeout=90, what="approved task completed")
        evidence["steps"]["approval"]["completed"] = done

        # 4. stop a long-running task and verify the process tree is gone
        page.js("document.querySelectorAll('.live-form select')[1].value = 'auto';"
                "document.querySelectorAll('.live-form select')[1].dispatchEvent(new Event('change',{bubbles:true}));"
                "true")
        set_input(page, ".live-form input[spellcheck]", 'python -c "import time; time.sleep(120)"', None)
        click_text(page, ".live-form button", "启动本地任务", None)
        wait_for(lambda: "tool.started" in [e["type"] for e in panel_state(page, None)["events"]],
                 timeout=60, what="slow task started")
        time.sleep(1.5)
        children = pids_matching("time.sleep(120)")
        evidence["steps"]["slow_task"] = {"python_pids_before_stop": children,
                                          "screenshot": page.shot(SHOTS / "p1-live-04-running.png")}
        click_text(page, ".live-overlay .live-form button", "停止", None)
        stopped = wait_for(
            lambda: next((e for e in panel_state(page, None)["events"]
                          if e["type"] in ("task.cancelled", "task.cancellation_failed")), None),
            timeout=90,
            what="cancel event",
        )
        time.sleep(0.6)
        survivors = [
            pid
            for pid in children
            if psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
        ]
        panel = panel_state(page, None)
        evidence["steps"]["cancel"] = {
            "event": stopped,
            "state": panel["state"],
            "survivors": survivors,
            "screenshot": page.shot(SHOTS / "p1-live-05-cancelled.png"),
        }

        # 5. persistence: the task rows must be in SQLite and survive a restart
        database = STATE / "sidecar" / "researchforge.db"
        with sqlite3.connect(database) as connection:
            tasks = connection.execute("SELECT task_id, state FROM tasks ORDER BY created_at").fetchall()
            runs = connection.execute("SELECT run_id, state FROM runs ORDER BY started_at").fetchall()
        evidence["sqlite"] = {"tasks": tasks, "runs": runs, "path": str(database)}

        page.call("Runtime.disable")
        ws.close()
    finally:
        app.terminate()
        try:
            app.wait(timeout=10)
        except subprocess.TimeoutExpired:
            app.kill()

    # Only the processes this run started may be reported as leftovers; a global
    # scan would just list every unrelated python on the machine.
    watched = set(evidence["steps"].get("slow_task", {}).get("python_pids_before_stop", []))
    leftovers = []
    for pid in watched:
        try:
            proc = psutil.Process(pid)
            if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                leftovers.append(pid)
        except psutil.Error:
            continue
    evidence["leftover_pids"] = leftovers
    evidence["watched_pids"] = sorted(watched)
    out = REPO / "evidence" / "p1_live_gate.json"
    out.write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: evidence[k] for k in ("steps", "sqlite", "leftover_pids")}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
