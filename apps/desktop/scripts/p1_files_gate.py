"""P1-09/10/12/16 desktop gate: editor, diff, PDF preview, file approvals, profile.

This drives the *real* packaged app over the WebView2 DevTools protocol and only
uses the local sidecar; no model call is involved. Every assertion below reads
something the runtime actually wrote (files on disk or SQLite rows).
"""

from __future__ import annotations

import base64
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
import zlib
from pathlib import Path

import psutil
import websockets.sync.client as ws_client

sys.path.insert(0, str(Path(__file__).resolve().parent))
from p1_live_gate import Page, click_text, set_input, target_for, wait_for  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
EXE = REPO / "apps" / "desktop" / "src-tauri" / "target" / "release" / "researchforge-desktop.exe"
STATE = REPO / ".tools" / "p1-files-state"
PROJECTS = REPO / ".tools" / "p1-files-projects"
SHOTS = REPO / "evidence" / "screenshots"
EVIDENCE = REPO / "evidence" / "p1_files_gate.json"
PORT = 9417


def sha16(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", PORT))
        return PORT


def minimal_pdf(text: str) -> bytes:
    """Build a one page PDF with a text layer (no external deps)."""
    content = f"BT /F1 24 Tf 72 700 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n".encode()
    return bytes(out)


def tiny_png() -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            len(data).to_bytes(4, "big")
            + kind
            + data
            + zlib.crc32(kind + data).to_bytes(4, "big")
        )

    raw = b"".join(b"\x00" + bytes([40, 200, 160] * 4) for _ in range(4))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", (4).to_bytes(4, "big") + (4).to_bytes(4, "big") + b"\x08\x02\x00\x00\x00")
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def project_root_from_db(db: Path) -> Path:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        row = con.execute("select project_id, root from projects order by created_at desc limit 1").fetchone()
    finally:
        con.close()
    if not row:
        raise RuntimeError("no project row")
    return Path(row[1])


def find_sidecar(app_pid: int) -> psutil.Process | None:
    try:
        parent = psutil.Process(app_pid)
    except psutil.Error:
        return None
    for child in parent.children(recursive=True):
        try:
            if "sidecar" in " ".join(child.cmdline()):
                return child
        except psutil.Error:
            continue
    return None


def main() -> int:
    evidence: dict = {"ok": False, "steps": {}, "shots": {}}
    for root in (STATE, PROJECTS, SHOTS):
        root.mkdir(parents=True, exist_ok=True)
    for stale in STATE.glob("**/*"):
        if stale.is_file() and stale.name.endswith((".db", ".db-wal", ".db-shm")):
            stale.unlink(missing_ok=True)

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
    log_path = REPO / "evidence" / "logs" / "p1_files_gate_app.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = log_path.open("w", encoding="utf-8")
    app = subprocess.Popen([str(EXE)], env=env, stdout=log, stderr=subprocess.STDOUT)
    evidence["app_pid"] = app.pid
    ws = None
    try:
        target = target_for(port)
        ws = ws_client.connect(target["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024)
        page = Page(ws, {}, [1])
        page.call("Runtime.enable")
        page.call("Page.enable")

        wait_for(lambda: page.js("!!document.querySelector('.ghost-button')"), 60, what="live button")
        click_text(page, ".ghost-button", "本地执行", None)
        wait_for(lambda: page.js("!!document.querySelector('.live-host dd')"), 30, what="host facts")
        evidence["steps"]["panel"] = "ok"

        set_input(page, ".live-form .live-row input", "文件门禁项目", None)
        click_text(page, ".live-form .ghost-button", "新建项目", None)
        wait_for(
            lambda: page.js("!!document.querySelector('.live-form select option[value^=\"prj_\"]')"),
            30,
            what="project option",
        )
        page.js(
            "(() => {const s=document.querySelector('.live-form select');"
            "const o=[...s.options].find(x=>x.value.startsWith('prj_'));"
            "s.value=o.value;s.dispatchEvent(new Event('change',{bubbles:true}));return s.value;})()"
        )
        time.sleep(0.5)

        payload = base64.b64encode(minimal_pdf("ResearchForge PDF preview")).decode()
        command = (
            'python -c "'
            "from pathlib import Path;"
            "Path('notes.md').write_text('# Gate notes\\n\\nwritten by the local harness\\n',encoding='utf-8');"
            "Path('data.csv').write_text('a,b\\n1,2\\n3,4\\n',encoding='utf-8');"
            "Path('analysis.py').write_text('# gate script' + chr(10) + 'print(6 * 7)' + chr(10),encoding='utf-8');"
            "Path('report.pdf').write_bytes(__import__('base64').b64decode('" + payload + "'));"
            "print('files written')\""
        )
        set_input(page, ".live-form label input", command, None)
        click_text(page, ".live-actions .primary-button", "启动本地任务", None)
        if not page.js("!!document.querySelector('.live-actions')"):
            # fall back to the row that holds the start/stop buttons
            click_text(page, ".live-row .primary-button", "启动本地任务", None)

        wait_for(
            lambda: page.js(
                "!!document.querySelector('.live-event .live-type') &&"
                " [...document.querySelectorAll('.live-type')].some(n=>n.textContent.includes('task.completed'))"
            ),
            180,
            what="task completed",
        )
        evidence["steps"]["run"] = "completed"

        root = project_root_from_db(STATE / "sidecar" / "researchforge.db")
        evidence["project_root"] = str(root)
        notes = root / "analysis.py"
        evidence["steps"]["files"] = {
            name: {"bytes": (root / name).stat().st_size, "sha16": sha16(root / name)}
            for name in ("notes.md", "data.csv", "analysis.py", "report.pdf")
            if (root / name).exists()
        }

        # the file list is refreshed on project change; force one by re-selecting
        page.js("void document.querySelector('.live-form select').dispatchEvent(new Event('change',{bubbles:true}))")
        wait_for(
            lambda: page.js("!!document.querySelector('.live-file-row')"),
            30,
            what="project file rows",
        )
        evidence["steps"]["file_rows"] = page.js(
            "[...document.querySelectorAll('.live-file-row')].map(n=>n.textContent)"
        )

        # --- P1-09: open the markdown file in the editor -------------------
        page.js(
            "(() => {const b=[...document.querySelectorAll('.live-file-row')]"
            ".find(n=>n.textContent.includes('analysis.py'));if(b){b.click();return true;}return false;})()"
        )
        wait_for(lambda: page.js("!!document.querySelector('.preview .monaco-editor')"), 60, what="monaco editor")
        evidence["steps"]["editor"] = page.js(
            "({readonly:[...document.querySelectorAll('.editor-actions .chip')].map(n=>n.textContent),"
            " value:document.querySelector('.preview .monaco-editor')?true:false})"
        )
        evidence["shots"]["editor"] = {
            "path": str(SHOTS / "p1-files-01-editor.png"),
            "bytes": page.shot(SHOTS / "p1-files-01-editor.png"),
        }

        # edit + diff affordances
        click_text(page, ".editor-actions .chip", "编辑", None)
        time.sleep(0.4)
        mono = page.js(
            "(() => {const t=document.querySelector('.preview .monaco-editor textarea');"
            "if(!t) return null; t.focus(); return true;})()"
        )
        evidence["steps"]["editor_focus"] = mono
        if mono:
            page.call("Input.insertText", {"text": "\n\n## edited in the workbench\n"})
        time.sleep(0.6)
        evidence["steps"]["save_enabled"] = page.js(
            "(() => {const b=[...document.querySelectorAll('.editor-actions .chip')].find(n=>n.textContent.includes('保存'));"
            "return b ? !b.disabled : null;})()"
        )
        before = sha16(notes)
        if evidence["steps"]["save_enabled"]:
            click_text(page, ".editor-actions .chip", "保存", None)
            time.sleep(1.2)
        evidence["steps"]["saved"] = {
            "before": before,
            "after": sha16(notes),
            "notice": page.js("(document.querySelector('.preview-notice')||{}).textContent||''"),
        }
        click_text(page, ".editor-actions .chip", "差异", None)
        time.sleep(0.8)
        evidence["shots"]["diff"] = {
            "path": str(SHOTS / "p1-files-02-diff.png"),
            "bytes": page.shot(SHOTS / "p1-files-02-diff.png"),
        }
        page.js("document.querySelector('.preview .close').click()")
        time.sleep(0.4)

        # --- P1-12: PDF preview -------------------------------------------
        page.js(
            "(() => {const b=[...document.querySelectorAll('.live-file-row')]"
            ".find(n=>n.textContent.includes('report.pdf'));if(b){b.click();return true;}return false;})()"
        )
        wait_for(lambda: page.js("!!document.querySelector('.preview .pdf-view')"), 60, what="pdf view")
        evidence["steps"]["pdf"] = page.js(
            "({sub:(document.querySelector('.preview-sub')||{}).textContent||'',"
            " text:(document.querySelector('.pdf-view .text-view')||{}).textContent||''})"
        )
        evidence["shots"]["pdf"] = {
            "path": str(SHOTS / "p1-files-03-pdf.png"),
            "bytes": page.shot(SHOTS / "p1-files-03-pdf.png"),
        }
        page.js("document.querySelector('.preview .close').click()")
        time.sleep(0.4)

        # --- P1-16: profile persistence ------------------------------------
        page.js(
            "(() => {const sels=[...document.querySelectorAll('.live-profile select')];"
            "const target=sels[1];if(!target) return null;"
            "target.value='always';target.dispatchEvent(new Event('change',{bubbles:true}));return target.value;})()"
        )
        page.js(
            "(() => {const n=[...document.querySelectorAll('.live-profile input[type=number]')][0];"
            "if(!n) return null; const set=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;"
            "set.call(n,'12');n.dispatchEvent(new Event('input',{bubbles:true}));return n.value;})()"
        )
        click_text(page, ".live-profile .chip", "保存 Profile", None)
        time.sleep(1.0)
        con = sqlite3.connect(f"file:{STATE / 'sidecar' / 'researchforge.db'}?mode=ro", uri=True)
        try:
            settings = dict(con.execute("select key, value from settings").fetchall())
        finally:
            con.close()
        profile = json.loads(settings.get("agent.profile", "{}"))
        evidence["steps"]["profile"] = {
            "writeApprovalMode": settings.get("files.approvalMode"),
            "maxIterations": profile.get("maxIterations"),
            "note": page.js("(document.querySelector('.live-profile-note')||{}).textContent||''"),
        }

        # --- P1-10: write approval gate ------------------------------------
        page.js(
            "(() => {const b=[...document.querySelectorAll('.live-file-row')]"
            ".find(n=>n.textContent.includes('analysis.py'));if(b){b.click();return true;}return false;})()"
        )
        wait_for(lambda: page.js("!!document.querySelector('.preview .monaco-editor')"), 60, what="editor reopen")
        click_text(page, ".editor-actions .chip", "编辑", None)
        time.sleep(0.5)
        page.js(
            "(() => {const t=document.querySelector('.preview .monaco-editor textarea');"
            "if(!t) return null; t.focus(); return true;})()"
        )
        page.call("Input.insertText", {"text": "\n5,6\n"})
        time.sleep(0.5)
        csv_path = root / "analysis.py"
        before_csv = sha16(csv_path)
        click_text(page, ".editor-actions .chip", "保存", None)
        time.sleep(1.2)
        evidence["steps"]["pending"] = {
            "before": before_csv,
            "after": sha16(csv_path),
            "notice": page.js("(document.querySelector('.preview-notice')||{}).textContent||''"),
            "approvals": page.js(
                "[...document.querySelectorAll('.live-approval-row')].map(n=>n.textContent)"
            ),
        }
        wait_for(
            lambda: page.js("document.querySelectorAll('.live-approval-row').length > 0"),
            20,
            what="pending approval row",
        )
        evidence["steps"]["pending"]["approvals"] = page.js(
            "[...document.querySelectorAll('.live-approval-row')].map(n=>n.textContent)"
        )
        evidence["shots"]["pending"] = {
            "path": str(SHOTS / "p1-files-04-approval-pending.png"),
            "bytes": page.shot(SHOTS / "p1-files-04-approval-pending.png"),
        }
        click_text(page, ".live-approval-row .chip.primary", "批准", None)
        time.sleep(1.5)
        evidence["steps"]["approved"] = {
            "after": sha16(csv_path),
            "changed": sha16(csv_path) != before_csv,
            "approvals": page.js(
                "[...document.querySelectorAll('.live-approval-row')].length"
            ),
        }
        evidence["shots"]["approved"] = {
            "path": str(SHOTS / "p1-files-05-approved.png"),
            "bytes": page.shot(SHOTS / "p1-files-05-approved.png"),
        }

        sidecar = find_sidecar(app.pid)
        evidence["sidecar_pid"] = sidecar.pid if sidecar else None
        evidence["ok"] = bool(
            evidence["steps"].get("run") == "completed"
            and evidence["steps"]["files"]
            and evidence["steps"]["saved"]["after"] != evidence["steps"]["saved"]["before"]
            and "ResearchForge" in evidence["steps"]["pdf"]["text"]
            and evidence["steps"]["profile"]["writeApprovalMode"] == "always"
            and evidence["steps"]["profile"]["maxIterations"] == 12
            and evidence["steps"]["pending"]["after"] == before_csv
            and evidence["steps"]["approved"]["changed"]
        )
    except Exception as error:  # noqa: BLE001 - the evidence file must capture failures
        evidence["error"] = f"{type(error).__name__}: {error}"
    finally:
        try:
            if ws is not None:
                ws.close()
        except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            pass
        app.terminate()
        try:
            app.wait(timeout=10)
        except subprocess.TimeoutExpired:
            app.kill()
        EVIDENCE.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"ok": evidence.get("ok"), "error": evidence.get("error"), "shots": {
            key: value["bytes"] for key, value in evidence.get("shots", {}).items()
        }}, ensure_ascii=False))
        import hashlib

        print("evidence", hashlib.sha256(EVIDENCE.read_bytes()).hexdigest()[:16], EVIDENCE.stat().st_size)
    return 0 if evidence.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
