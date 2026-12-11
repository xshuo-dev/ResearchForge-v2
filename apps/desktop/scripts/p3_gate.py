"""P3 gate: drive the real packaged desktop app through the thesis studio.

Everything here runs against the shipped binary: the sidecar parser, the docx writer,
the Tiptap editor and the CDP-driven window. The literature search hits Crossref for
real, so the gate also proves the network path works from inside the desktop process.
"""

from __future__ import annotations

import json
import os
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
STATE = REPO / ".tools" / "p3-gate-state"
PROJECTS = REPO / ".tools" / "p3-gate-projects"
SHOTS = REPO / "evidence" / "screenshots"
EVIDENCE = REPO / "evidence" / "p3_gate.json"

CHAPTER_TEXT = """# 引言

深度学习的注意力机制改变了序列建模的方式。本文检查它在小样本场景下的表现。

如图 9 所示，训练曲线在第三轮出现拐点。

图 1: 训练损失随轮次的变化

我们还需要说明设备条件与随机种子，避免把未运行的结果当成结论。
"""

CLAIM_TEXT = "在固定随机种子下，对照组与实验组的均值差异约为 2.2。"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def sha16(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def main() -> int:
    evidence: dict = {"ok": False, "steps": {}, "shots": {}}
    for root in (STATE, PROJECTS, SHOTS):
        root.mkdir(parents=True, exist_ok=True)
    for stale in STATE.glob("**/*"):
        if stale.is_file() and stale.name.endswith((".db", ".db-wal", ".db-shm")):
            stale.unlink(missing_ok=True)
    if PROJECTS.exists():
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
        }
    )
    log_path = REPO / "evidence" / "logs" / "p3_gate_app.log"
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
        set_input(page, ".live-form .live-row input", "论文门禁项目", None)
        click_text(page, ".live-form .ghost-button", "新建项目", None)
        wait_for(
            lambda: page.js("!!document.querySelector('.live-form select option[value^=\"prj_\"]')"),
            30,
            what="project option",
        )
        time.sleep(0.8)
        click_text(page, ".ghost-button", "关闭", None) if page.js(
            "!!document.querySelector('.live-overlay')"
        ) else None

        click_text(page, ".ghost-button", "论文工作室", None)
        wait_for(lambda: page.js("!!document.querySelector('.thesis-overlay')"), 20, what="thesis overlay")
        evidence["steps"]["opened"] = True

        # 1. create the workspace (undergraduate skeleton)
        set_input(page, ".thesis-setup label input", "注意力机制小样本实验", None)
        click_text(page, ".thesis-actions .chip", "新建工作区", None)
        wait_for(lambda: page.js("!!document.querySelector('.thesis-chapters')"), 60, what="chapter list")
        chapters = page.js(
            "document.querySelectorAll('.thesis-chapter').length"
        )
        evidence["steps"]["chapters"] = chapters
        page.shot(SHOTS / "p3-01-chapters.png")

        # 2. write a chapter body through the plain-text view (same field the editor saves)
        click_text(page, ".thesis-toolbar .chip", "查看 Markdown", None)
        wait_for(lambda: page.js("!!document.querySelector('.thesis-plain')"), 15, what="plain editor")
        page.js(
            """(() => {
              const area = document.querySelector('.thesis-plain');
              const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
              setter.call(area, %s);
              area.dispatchEvent(new Event('input', { bubbles: true }));
              return area.value.length;
            })()"""
            % json.dumps(CHAPTER_TEXT)
        )
        time.sleep(0.4)
        click_text(page, ".thesis-toolbar .chip.primary", "保存", None)
        wait_for(
            lambda: page.js("!!document.querySelector('.thesis-notice.ok')"),
            30,
            what="save notice",
        )
        evidence["steps"]["saved"] = page.js(
            "document.querySelector('.thesis-notice.ok') ? document.querySelector('.thesis-notice.ok').textContent : ''"
        )

        # 3. real literature search through the sidecar's Crossref client
        click_text(page, ".thesis-tabs .tab", "文献", None)
        wait_for(lambda: page.js("!!document.querySelector('.thesis-works')"), 15, what="literature tab")
        click_text(page, ".thesis-row .chip.primary", "检索", None)
        wait_for(
            lambda: page.js("document.querySelectorAll('.thesis-works li').length > 0"),
            120,
            what="search results",
        )
        works = page.js(
            "[...document.querySelectorAll('.thesis-works li')].slice(0,3).map(n=>({"
            "title: n.querySelector('strong')?.textContent || '',"
            "pill: n.querySelector('.pill')?.textContent || '',"
            "prov: n.querySelector('.thesis-prov')?.textContent || ''}))"
        )
        evidence["steps"]["works"] = works
        page.shot(SHOTS / "p3-02-literature.png")

        # 4. register a claim with no sources: it must land as unsupported
        click_text(page, ".thesis-tabs .tab", "证据", None)
        wait_for(lambda: page.js("!!document.querySelector('.thesis-claims')"), 15, what="evidence tab")
        set_input(page, ".thesis-row input", CLAIM_TEXT, None)
        click_text(page, ".thesis-row .chip", "登记", None)
        wait_for(
            lambda: page.js("document.querySelectorAll('.thesis-claims li .pill').length > 0"),
            30,
            what="claim pill",
        )
        evidence["steps"]["claim"] = page.js(
            "document.querySelector('.thesis-claims li .pill').textContent"
        )

        # 5. the checker must flag the dangling "图 9" reference
        click_text(page, ".thesis-tabs .tab", "校对", None)
        wait_for(lambda: page.js("!!document.querySelector('.thesis-problems')"), 15, what="proof tab")
        problems = page.js(
            "[...document.querySelectorAll('.thesis-problems li')].map(n=>n.textContent.trim()).slice(0,5)"
        )
        evidence["steps"]["problems"] = problems
        page.shot(SHOTS / "p3-03-proof.png")

        # 6. export a real docx through the sidecar
        click_text(page, ".thesis-tabs .tab", "导出", None)
        wait_for(lambda: page.js("!!document.querySelector('.thesis-body')"), 15, what="export tab")
        click_text(page, ".thesis-body .chip.primary", "生成 Word 文档", None)
        wait_for(lambda: page.js("!!document.querySelector('.thesis-export')"), 120, what="export card")
        evidence["steps"]["export"] = page.js(
            "(() => {const card=document.querySelector('.thesis-export');"
            "return {head: card.children[0]?.textContent || '',"
            "path: card.children[1]?.textContent || '',"
            "sha: card.children[2]?.textContent || ''};})()"
        )
        page.shot(SHOTS / "p3-04-export.png")

        db = STATE / "sidecar" / "researchforge.db"
        rows = {}
        if db.exists():
            with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
                for table in ("thesis_projects", "thesis_chapters", "thesis_documents", "projects"):
                    rows[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                rows["chapter_title"] = conn.execute(
                    "SELECT title FROM thesis_chapters ORDER BY order_index LIMIT 1"
                ).fetchone()
        evidence["db"] = rows

        exported = evidence["steps"]["export"].get("path", "")
        docx = Path(exported) if exported else None
        evidence["export_on_disk"] = bool(docx and docx.exists())
        if docx and docx.exists():
            evidence["export_sha16"] = sha16(docx)
            evidence["export_bytes"] = docx.stat().st_size

        evidence["ok"] = bool(
            chapters >= 10
            and works
            and evidence["steps"]["claim"] == "unsupported"
            and any("figure9" in str(item).lower() or "broken" in str(item).lower() for item in problems)
            and evidence["export_on_disk"]
        )
    except Exception as error:  # noqa: BLE001 - the gate records what happened
        evidence["error"] = f"{type(error).__name__}: {error}"
        evidence["steps"]["last_dom"] = None
    finally:
        try:
            app.terminate()
            app.wait(timeout=10)
        except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            try:
                app.kill()
            except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
                pass
        log.close()

    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
    import hashlib

    digest = hashlib.sha256(EVIDENCE.read_bytes()).hexdigest()[:16]
    print(json.dumps({"ok": evidence["ok"], "error": evidence.get("error"), "sha16": digest}, ensure_ascii=False))
    return 0 if evidence["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
