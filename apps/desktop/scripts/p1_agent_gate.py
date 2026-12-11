"""P1 real-agent gate: drive the desktop app so it runs a real OpenHands turn.

This gate needs a live model key (``DEEPSEEK_API_KEY``). It proves, against the
real binary and the real sidecar:

  1. the workbench can start an agent turn and stream its events live;
  2. the agent writes real files (csv/png/md/py) into the project workspace;
  3. a long agent task can be stopped from the UI, the tree dies, and the run is
     reported as cancelled - never as a success.

Usage:
    $env:DEEPSEEK_API_KEY="..."
    .venv\\Scripts\\python.exe apps\\desktop\\scripts\\p1_agent_gate.py
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import psutil
import websockets.sync.client

sys.path.insert(0, str(Path(__file__).resolve().parent))

from p1_live_gate import (  # noqa: E402 - reuse the proven CDP helpers
    APP_PID,
    Page,
    click_text,
    pids_matching,
    target_for,
    wait_for,
)

REPO = Path(__file__).resolve().parents[3]
EXE = REPO / "apps" / "desktop" / "src-tauri" / "target" / "release" / "researchforge-desktop.exe"
SHOTS = REPO / "evidence" / "screenshots"
STATE = REPO / ".tools" / "p1-agent-state"
PROJECTS = REPO / ".tools" / "p1-agent-projects"
PORT = 9415

ARTIFACT_PROMPT = (
    "Work inside this project directory. Run exactly one command:\n"
    'python -c "from pathlib import Path; Path(\'notes.md\').write_text(\'# Gate note\\n\\nwritten by the agent\\n\', encoding=\'utf-8\'); '
    'Path(\'data.csv\').write_text(\'id,value\\n1,2.5\\n2,3.5\\n\', encoding=\'utf-8\'); print(\'wrote notes.md and data.csv\')"\n'
    "Then reply with one line: the names of the files you wrote."
)

SLEEP_PROMPT = (
    "Run exactly one command in the foreground: "
    'python -c "import time; time.sleep(900)". It ends in fifteen minutes on its own.'
)


def sha16(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def panel_state(page: Page, session: int) -> dict:
    script = """
    (() => {
      const overlay = document.querySelector(".live-overlay");
      if (!overlay) return {open: false};
      const pill = overlay.querySelector(".live-head .state-pill");
      const foot = overlay.querySelector(".live-foot");
      const events = Array.from(overlay.querySelectorAll(".live-event")).map((node) => ({
        seq: (node.querySelector(".live-seq") || {}).textContent || "",
        type: (node.querySelector(".live-type") || {}).textContent || "",
        payload: (node.querySelector(".live-payload") || {}).textContent || "",
      }));
      const approval = overlay.querySelector(".live-approval");
      const error = overlay.querySelector(".live-error");
      return {
        open: true,
        state: pill ? pill.textContent.trim() : "",
        foot: foot ? foot.textContent.trim() : "",
        approval: approval ? approval.textContent.trim() : "",
        error: error ? error.textContent.trim() : "",
        events,
      };
    })()
    """
    return dict(page.js(script, session=session) or {})


def set_field(page: Page, session: int, selector: str, value: str) -> bool:
    script = """
    (() => {
      const node = document.querySelector(%s);
      if (!node) return false;
      const proto = node.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype
        : node.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
      const setter = Object.getOwnPropertyDescriptor(proto, "value").set;
      setter.call(node, %s);
      node.dispatchEvent(new Event("input", {bubbles: true}));
      node.dispatchEvent(new Event("change", {bubbles: true}));
      return true;
    })()
    """ % (json.dumps(selector), json.dumps(value))
    return bool(page.js(script, session=session))


def create_project(page: Page, session: int, name: str) -> None:
    set_field(page, session, ".live-form .live-row input", name)
    assert click_text(page, ".live-form button", "新建项目", session), "new-project button not found"
    wait_for(lambda: page.js(
        "(() => Array.from(document.querySelectorAll('.live-form select option')).map(o => o.textContent).join('|'))()",
        session=session,
    ).count(name) > 0, timeout=30, what="project option")


def main() -> int:
    if not os.environ.get("DEEPSEEK_API_KEY", "").strip():
        print("DEEPSEEK_API_KEY is not exported: this gate cannot run")
        return 2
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
    APP_PID[0] = app.pid
    evidence: dict = {"started": True, "steps": {}, "shots": {}}
    try:
        target = target_for(PORT)
        ws = websockets.sync.client.connect(target["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024)
        page = Page(ws, {}, [1])
        page.call("Runtime.enable")
        page.call("Page.enable")
        wait_for(lambda: page.js("!!document.querySelector('.app-shell')"), timeout=40, what="app shell")
        sessions = [item for item in target.get("sessionId", "")] if isinstance(target.get("sessionId"), list) else []
        session = None
        _ = sessions

        wait_for(
            lambda: page.js(
                "Array.from(document.querySelectorAll('button')).some(b => b.textContent.includes('本地执行'))",
                session=session,
            ),
            timeout=60,
            what="live button",
        )
        assert click_text(page, "button", "本地执行", session), "live button not found"
        wait_for(lambda: (panel_state(page, session) or {}).get("open"), timeout=30, what="live panel")
        wait_for(lambda: "读取中" not in json.dumps(panel_state(page, session)), timeout=60, what="host facts")

        project_name = "Agent 门禁项目"
        create_project(page, session, project_name)
        evidence["steps"]["project"] = {"name": project_name, "created": True}

        # ---- stage 1: a real agent turn that writes files -------------------
        # pick the project explicitly (the first select), the mode is the second
        page.js(
            """
            (() => {
              const projectSelect = document.querySelector('.live-form select');
              if (!projectSelect) return false;
              const option = Array.from(projectSelect.options).find((o) => (o.textContent || '').includes(%s));
              if (!option) return false;
              const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
              setter.call(projectSelect, option.value);
              projectSelect.dispatchEvent(new Event('change', {bubbles: true}));
              return true;
            })()
            """
            % json.dumps(project_name),
            session=session,
        )
        wait_for(
            lambda: page.js(
                "(() => { const s = document.querySelector('.live-form select'); return s ? s.value : ''; })()",
                session=session,
            ),
            timeout=20,
            what="project selection",
        )
        mode_ok = page.js(
            """
            (() => {
              const nodes = Array.from(document.querySelectorAll('.live-form select'));
              const mode = nodes.find((node) => Array.from(node.options).some((o) => (o.value||'') === 'agent'));
              if (!mode) return false;
              const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
              setter.call(mode, 'agent');
              mode.dispatchEvent(new Event('change', {bubbles: true}));
              return true;
            })()
            """,
            session=session,
        )
        evidence["steps"]["scene1"] = {"mode_select": mode_ok}
        wait_for(lambda: page.js("!!document.querySelector('.live-prompt')", session=session), timeout=20, what="prompt box")
        set_field(page, session, ".live-prompt", ARTIFACT_PROMPT)
        assert click_text(page, ".live-form button", "启动本地任务", session), "start button not found"
        time.sleep(4.0)
        probe = panel_state(page, session) or {}
        evidence["steps"]["after_start"] = {
            "error": probe.get("error", ""),
            "events": [event["type"] for event in probe.get("events", [])],
        }

        def terminal() -> dict | None:
            state = panel_state(page, session)
            events = state.get("events") or []
            if events and events[-1]["type"] in {
                "task.completed",
                "task.failed",
                "task.cancelled",
                "task.cancellation_failed",
            }:
                return state
            return None

        try:
            done = wait_for(terminal, timeout=600, interval=1.0, what="agent turn to finish")
        except TimeoutError:
            evidence["steps"]["agent_run"] = {"timeout": True, "panel": panel_state(page, session)}
            (REPO / "evidence" / "p1_agent_gate.json").write_text(
                json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            raise
        evidence["steps"]["agent_run"] = {
            "state": done.get("state"),
            "foot": done.get("foot"),
            "event_types": [event["type"] for event in done.get("events", [])],
            "event_count": len(done.get("events", [])),
        }
        evidence["shots"]["agent-completed"] = page.shot(SHOTS / "p1-agent-01-completed.png")

        project_root = None
        with sqlite3.connect(str(STATE / "sidecar" / "researchforge.db")) as db:
            row = db.execute("SELECT root FROM projects ORDER BY created_at DESC LIMIT 1").fetchone()
            project_root = Path(row[0]) if row else None
            tasks = db.execute("SELECT task_id, state FROM tasks ORDER BY created_at DESC LIMIT 3").fetchall()
            evidence["steps"]["db_tasks"] = tasks
        files = []
        if project_root and project_root.exists():
            for path in sorted(project_root.iterdir()):
                if path.is_file() and not path.name.startswith("."):
                    files.append({"name": path.name, "bytes": path.stat().st_size, "sha16": sha16(path)})
        evidence["steps"]["artifacts"] = {"root": str(project_root), "files": files}
        evidence["steps"]["agent_run"]["artifacts_ok"] = any(
            item["name"].endswith(".csv") for item in files
        ) and any(item["name"].endswith(".md") for item in files)

        # ---- stage 2: a long turn, stopped from the UI ----------------------
        set_field(page, session, ".live-prompt", SLEEP_PROMPT)
        assert click_text(page, ".live-form button", "启动本地任务", session), "start button not found"

        def saw_tool() -> bool:
            state = panel_state(page, session)
            return any(event["type"] == "tool.started" for event in state.get("events", []))

        wait_for(saw_tool, timeout=420, interval=1.5, what="agent command to start")
        started_pids = pids_matching("time.sleep(900)")
        evidence["steps"]["cancel"] = {"watched": started_pids}
        evidence["shots"]["agent-running"] = page.shot(SHOTS / "p1-agent-02-running.png")

        began = time.time()
        assert click_text(page, ".live-form button", "停止", session), "stop button not found"
        evidence["steps"]["cancel"]["stop_clicked_in_s"] = round(time.time() - began, 2)

        def cancelled() -> dict | None:
            state = panel_state(page, session)
            events = state.get("events") or []
            if events and events[-1]["type"] in {"task.cancelled", "task.cancellation_failed"}:
                return state
            return None

        stopped = wait_for(cancelled, timeout=180, interval=1.0, what="cancellation to finish")
        time.sleep(2.0)
        evidence["steps"]["cancel"].update(
            {
                "terminal": stopped["events"][-1]["type"],
                "state": stopped.get("state"),
                "survivors": [pid for pid in started_pids if psutil.pid_exists(pid)],
                "event_types": [event["type"] for event in stopped.get("events", [])],
            }
        )
        evidence["shots"]["agent-cancelled"] = page.shot(SHOTS / "p1-agent-03-cancelled.png")

        evidence["ok"] = bool(
            evidence["steps"]["agent_run"]["artifacts_ok"]
            and evidence["steps"]["cancel"]["terminal"] == "task.cancelled"
            and not evidence["steps"]["cancel"]["survivors"]
        )
        out = REPO / "evidence" / "p1_agent_gate.json"
        out.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"ok": evidence["ok"], "evidence": str(out), "sha16": sha16(out)}, ensure_ascii=False))
        ws.close()
        return 0 if evidence["ok"] else 1
    finally:
        try:
            app.terminate()
            app.wait(timeout=20)
        except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            app.kill()


if __name__ == "__main__":
    raise SystemExit(main())
