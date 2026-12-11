"""P4 gate: drive the real packaged desktop app through the deep-research console.

Everything here runs against the shipped binary and its own sidecar: a project is
created through the UI, a real dataset is dropped inside that project, the LangGraph
workflow is started, the human review point is approved, and the resulting metrics,
artifacts and report are read back from disk. No value in the evidence file is
invented by this script: it only records what the run payload and the disk say.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import websockets.sync.client as ws_client

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "apps" / "desktop" / "scripts"))

from p1_live_gate import Page, click_text, set_input, target_for, wait_for  # noqa: E402

EXE = REPO / "apps" / "desktop" / "src-tauri" / "target" / "release" / "researchforge-desktop.exe"
STATE = REPO / ".tools" / "p4-gate-state"
PROJECTS = REPO / ".tools" / "p4-gate-projects"
SHOTS = REPO / "evidence" / "screenshots"
EVIDENCE = REPO / "evidence" / "p4_gate.json"

PROJECT_NAME = "P4 门禁项目"
RUN_TITLE = "x 对 y 的影响（固定种子）"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def sha16(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def write_dataset(root: Path, rows: int = 120) -> Path:
    rng = random.Random(20261107)
    lines = ["sample_id,x,y,group"]
    for index in range(rows):
        group = "control" if index % 2 == 0 else "treatment"
        x = round(rng.uniform(-3, 3), 6)
        y = round(1.5 * x + (0.0 if group == "control" else 2.0) + rng.gauss(0, 0.4), 6)
        lines.append(f"{index},{x},{y},{group}")
    path = root / "dataset.csv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path



def set_input_at(page: Page, selector: str, value: str, index: int) -> bool:
    """Write into the n-th match; the first field is the title, the second the dataset."""
    script = """
    (() => {
      const nodes = Array.from(document.querySelectorAll(%s));
      const node = nodes[%d];
      if (!node) return false;
      const proto = node.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
      const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
      setter.call(node, %s);
      node.dispatchEvent(new Event('input', { bubbles: true }));
      return true;
    })()
    """ % (json.dumps(selector), index, json.dumps(value))
    return bool(page.js(script))


def panel_state(page: Page) -> dict:
    return page.js(
        """(() => {
          const text = (selector) => {
            const node = document.querySelector(selector);
            return node ? (node.textContent || '').trim() : '';
          };
          const rows = [...document.querySelectorAll('.research-table tr')].map((row) =>
            [...row.querySelectorAll('th,td')].map((cell) => (cell.textContent || '').trim()));
          const stages = [...document.querySelectorAll('.research-stages li')].map((item) =>
            (item.textContent || '').trim());
          const artifacts = [...document.querySelectorAll('.research-card li span[title]')].map((item) => item.title);
          const claims = [...document.querySelectorAll('.research-card li .state-pill')].map((item) => (item.textContent || '').trim());
          return {
            pill: text('.research-head .state-pill'),
            notice: text('.banner'),
            review: text('.research-card.review p'),
            metrics: rows.filter((row) => row.length === 2),
            stages,
            claims,
            artifacts,
            report: text('.research-card p[title]'),
          };
        })()"""
    )


def main() -> int:
    evidence: dict = {"ok": False, "steps": {}, "shots": {}}
    for root in (STATE, PROJECTS, SHOTS):
        root.mkdir(parents=True, exist_ok=True)
    for stale in STATE.glob("**/*"):
        if stale.is_file() and stale.name.endswith((".db", ".db-wal", ".db-shm")):
            stale.unlink(missing_ok=True)
    shutil.rmtree(PROJECTS, ignore_errors=True)
    PROJECTS.mkdir(parents=True, exist_ok=True)

    port = free_port()
    env = dict(os.environ)
    env.update(
        {
            "RF_WORKSPACES_ROOT": str(REPO / "workspaces"),
            "RF_STATE_DIR": str(STATE),
            "RF_PROJECTS_ROOT": str(PROJECTS),
            "RF_WEBVIEW_DATA_DIR": str(REPO / ".tools" / "webview2"),
            "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": f"--remote-debugging-port={port}",
            "OPENHANDS_SUPPRESS_BANNER": "1",
            # the gate must not depend on a third-party literature API
            "RF_RESEARCH_LITERATURE": "off",
        }
    )
    log_path = REPO / "evidence" / "logs" / "p4_gate_app.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = log_path.open("w", encoding="utf-8")
    app = subprocess.Popen([str(EXE)], env=env, stdout=log, stderr=subprocess.STDOUT)
    evidence["app_pid"] = app.pid
    try:
        target = target_for(port)
        ws = ws_client.connect(target["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024)
        page = Page(ws, {}, [1])
        page.call("Runtime.enable")
        page.call("Page.enable")

        wait_for(lambda: page.js("!!document.querySelector('.ghost-button')"), 60, what="live button")
        click_text(page, ".ghost-button", "本地执行", None)
        wait_for(lambda: page.js("!!document.querySelector('.live-host dd')"), 30, what="host facts")
        set_input(page, ".live-form .live-row input", PROJECT_NAME, None)
        click_text(page, ".live-form .ghost-button", "新建项目", None)
        wait_for(
            lambda: page.js("!!document.querySelector('.live-form select option[value^=\"prj_\"]')"),
            30,
            what="project option",
        )
        time.sleep(0.6)
        project_id = page.js(
            "(() => { const s = document.querySelector('.live-form select'); return s ? s.value : ''; })()"
        )
        evidence["project"] = project_id
        click_text(page, ".ghost-button", "关闭", None)
        time.sleep(0.6)

        # the project root is a real row in the sidecar database
        db = sqlite3.connect(STATE / "sidecar" / "researchforge.db")
        row = db.execute("SELECT root FROM projects WHERE project_id = ?", (project_id,)).fetchone()
        db.close()
        assert row, "project row missing"
        root = Path(row[0])
        evidence["project_root"] = str(root)
        dataset = write_dataset(root)
        evidence["dataset"] = {"name": dataset.name, "bytes": dataset.stat().st_size, "sha16": sha16(dataset)}

        click_text(page, ".ghost-button", "深度科研", None)
        wait_for(lambda: page.js("!!document.querySelector('.research-overlay')"), 30, what="research overlay")
        evidence["steps"]["opened"] = True
        page.shot(SHOTS / "p4-01-start.png")

        set_input_at(page, ".research-card .field input", RUN_TITLE, 0)
        set_input_at(page, ".research-card .field input", "dataset.csv", 1)
        click_text(page, ".research-actions .chip", "开始运行", None)
        wait_for(
            lambda: "等待审核" in (page.js("(() => { const n = document.querySelector('.research-head .state-pill'); return n ? n.textContent : ''; })()") or ""),
            180,
            what="review interrupt",
        )
        mid = panel_state(page)
        evidence["steps"]["review"] = {
            "pill": mid["pill"],
            "question": mid["review"],
            "metrics": mid["metrics"],
            "stages": mid["stages"],
        }
        page.shot(SHOTS / "p4-02-review.png")

        click_text(page, ".research-actions .chip", "批准", None)
        wait_for(
            lambda: "已完成" in (page.js("(() => { const n = document.querySelector('.research-head .state-pill'); return n ? n.textContent : ''; })()") or ""),
            240,
            what="approved run",
        )
        done = panel_state(page)
        evidence["steps"]["approved"] = {
            "pill": done["pill"],
            "metrics": done["metrics"],
            "claims": done["claims"],
            "stages": done["stages"],
            "artifacts": done["artifacts"],
            "report": done["report"],
        }
        page.shot(SHOTS / "p4-03-completed.png")

        run_dirs = sorted((STATE / "sidecar" / "research").glob("rr_*"), key=lambda item: item.stat().st_mtime)
        assert run_dirs, "no research run directory"
        summary = json.loads((run_dirs[-1] / "summary.json").read_text(encoding="utf-8"))
        evidence["run_dir"] = run_dirs[-1].name
        evidence["summary"] = {
            "runId": summary.get("runId"),
            "decision": summary.get("decision"),
            "waiting": summary.get("waiting"),
            "metrics": summary.get("metrics"),
            "reportPath": summary.get("reportPath"),
        }
        report = Path(summary.get("reportPath") or "")
        evidence["report"] = {
            "exists": report.is_file(),
            "bytes": report.stat().st_size if report.is_file() else 0,
            "sha16": sha16(report) if report.is_file() else "",
        }
        artifacts = [Path(item) for item in summary.get("artifacts") or []]
        evidence["artifacts"] = [
            {"name": item.name, "bytes": item.stat().st_size if item.is_file() else 0, "sha16": sha16(item) if item.is_file() else ""}
            for item in artifacts
        ]

        # supervised command: a real interpreter run from the project directory
        set_input(page, ".research-row input", 'python -c "print(6 * 7)"', None)
        click_text(page, ".research-row .chip", "运行", None)
        wait_for(
            lambda: page.js("document.querySelectorAll('.research-list.commands li').length") > 0,
            120,
            what="command row",
        )
        time.sleep(1.5)
        commands = page.js(
            "[...document.querySelectorAll('.research-list.commands li')].map((item) => (item.textContent || '').trim())"
        )
        evidence["steps"]["command"] = commands[:3]
        page.shot(SHOTS / "p4-04-command.png")

        checks = {
            "overlay_opened": evidence["steps"].get("opened") is True,
            "review_blocked_the_run": "等待审核" in evidence["steps"]["review"]["pill"],
            "review_asked_a_question": bool(evidence["steps"]["review"]["question"]),
            "review_showed_metrics": len(evidence["steps"]["review"]["metrics"]) > 0,
            "approved_run_finished": "已完成" in evidence["steps"]["approved"]["pill"],
            "run_has_stages": len(evidence["steps"]["approved"]["stages"]) >= 5,
            "run_has_artifacts": evidence["report"]["exists"],
            "report_has_bytes": evidence["report"]["bytes"] > 200,
            "png_artifact_written": any(item["name"].endswith(".png") and item["bytes"] > 1000 for item in evidence["artifacts"]),
            "summary_says_approved": evidence["summary"]["decision"] == "approved",
            "command_ran": any("exit 0" in item for item in evidence["steps"]["command"]),
        }
        evidence["checks"] = checks
        evidence["ok"] = all(checks.values())
        return 0 if evidence["ok"] else 1
    except Exception as error:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        evidence["error"] = f"{type(error).__name__}: {error}"
        try:
            evidence["steps"]["panel"] = panel_state(page)  # type: ignore[possibly-undefined]
        except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            pass
        return 1
    finally:
        EVIDENCE.write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
        log.close()
        try:
            app.terminate()
            app.wait(timeout=15)
        except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            app.kill()
        for pid_file in ():
            pass


if __name__ == "__main__":
    raise SystemExit(main())
