"""RC2 isolated-distribution acceptance driver (WebView2 CDP only).

This script is launched BY the PowerShell orchestrator ``rc2_acceptance.ps1``.
It does NOT copy the bundle and does NOT launch the app: the orchestrator does
both (the app must be a direct child of the top-level shell so its packaged
sidecar interpreter is not filesystem-restricted). This driver only:

  * connects to the already-running app over WebView2 CDP,
  * drives the thesis studio (diagnostics, open with no project, create
    project/workspace/chapter, write + save, real Crossref search, DOCX export),
  * restarts and confirms the content persisted,
  * writes evidence JSON + screenshots under ``E:\\ResearchForge\\evidence``.

AI writing is deliberately NOT exercised: the F6 audit found no real model call
chain in the thesis path, so no AI-writing acceptance is claimed.

Modes:
    --phase 1 --port N    drive the create/save/search/export phase
    --phase 2 --port N    drive the restart/persistence phase
    --finalize            verify the exported DOCX, read the DB, compute ok
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "apps" / "desktop" / "scripts"))

from p1_live_gate import Page, click_text, set_input, target_for, wait_for  # noqa: E402

EVIDENCE = REPO / "evidence" / "rc2_acceptance.json"
SHOTS = REPO / "evidence" / "screenshots"

PROJECT_NAME = "RC2 验收论文项目"
TITLE = "注意力机制小样本实验"
CHAPTER_TEXT = """# 引言

深度学习的注意力机制改变了序列建模的方式。本文检查它在小样本场景下的表现。

如图 9 所示，训练曲线在第三轮出现拐点。

图 1: 训练损失随轮次的变化

我们还需要说明设备条件与随机种子，避免把未运行的结果当成结论。
"""


def load_evidence() -> dict:
    if EVIDENCE.exists():
        try:
            return json.loads(EVIDENCE.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            pass
    return {"ok": False, "steps": {}}


def save_evidence(evidence: dict) -> None:
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def chips(page: Page) -> list:
    return page.js("[...document.querySelectorAll('.topbar-right .status-chip')].map(n=>n.textContent.trim())") or []


def open_diagnostics(page: Page) -> None:
    page.js("(() => { document.querySelector('.topbar-right .status-chip.diag')?.click(); return true; })()")
    wait_for(lambda: page.js("!!document.querySelector('.runtime-grid')"), 20, what="runtime grid")


def read_runtime_grid(page: Page) -> dict:
    return page.js(
        """(() => {
          const grid = document.querySelector('.runtime-grid');
          if (!grid) return null;
          const dts = grid.querySelectorAll('dt');
          const dds = grid.querySelectorAll('dd');
          const out = {};
          dts.forEach((dt, i) => { out[(dt.textContent||'').trim()] = dds[i] ? (dds[i].textContent||'').trim() : ''; });
          return out;
        })()"""
    ) or {}


def wait_runtime_grid(page: Page, timeout: float = 30.0) -> dict:
    """Wait until the diagnostic grid has resolved real values (not the '-' defaults)."""
    wait_for(
        lambda: (read_runtime_grid(page).get("Python 路径") or "").strip() not in ("", "—"),
        timeout,
        what="runtime grid populated",
    )
    return read_runtime_grid(page)


def close_diagnostics(page: Page) -> None:
    page.js("(() => { window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'})); return true; })()")
    wait_for(lambda: not page.js("!!document.querySelector('.runtime-overlay')"), 10, what="diagnostics closed")


def set_labeled_input(page: Page, label: str, value: str) -> bool:
    return bool(
        page.js(
            """(() => {
              const labels = Array.from(document.querySelectorAll('.thesis-setup label'));
              const hit = labels.find((l) => (l.textContent||'').trim().startsWith(%s));
              if (!hit) return false;
              const input = hit.querySelector('input');
              if (!input) return false;
              const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
              setter.call(input, %s);
              input.dispatchEvent(new Event('input', {bubbles: true}));
              return true;
            })()"""
            % (json.dumps(label), json.dumps(value))
        )
    )


def set_textarea(page: Page, selector: str, value: str) -> bool:
    return bool(
        page.js(
            """(() => {
              const area = document.querySelector(%s);
              if (!area) return false;
              const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
              setter.call(area, %s);
              area.dispatchEvent(new Event('input', {bubbles: true}));
              return true;
            })()"""
            % (json.dumps(selector), json.dumps(value))
        )
    )


def read_textarea(page: Page, selector: str) -> str:
    return page.js("(document.querySelector(%s)||{}).value || ''" % json.dumps(selector)) or ""


def select_option_by_text(page: Page, selector: str, text: str) -> bool:
    return bool(
        page.js(
            """(() => {
              const sel = document.querySelector(%s);
              if (!sel) return false;
              const opt = Array.from(sel.options).find((o) => (o.textContent||'').trim() === %s);
              if (!opt) return false;
              const setter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value').set;
              setter.call(sel, opt.value);
              sel.dispatchEvent(new Event('change', {bubbles: true}));
              return true;
            })()"""
            % (json.dumps(selector), json.dumps(text))
        )
    )


def connect(port: int) -> Page:
    target = target_for(port, timeout=90)
    import websockets.sync.client as ws_client

    ws = ws_client.connect(target["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024)
    page = Page(ws, {}, [1])
    page.call("Runtime.enable")
    page.call("Page.enable")
    return page


def wait_live(page: Page, evidence: dict) -> None:
    wait_for(lambda: page.js("!!document.querySelector('.ghost-button')"), 90, what="topbar")
    evidence["topbar_chips"] = chips(page)
    wait_for(
        lambda: any("实时执行已连接" in item for item in chips(page)),
        90,
        what="live status chip",
    )
    evidence["topbar_chips_after_live"] = chips(page)


def drive_phase1(page: Page, evidence: dict, t0: float) -> None:
    wait_for(lambda: page.js("!!document.querySelector('.ghost-button')"), 90, what="topbar")
    # Capture diagnostics first: if the sidecar fails, the real error grid is
    # still recorded instead of being lost behind a live-status timeout.
    early: dict = {}
    try:
        open_diagnostics(page)
        try:
            early = wait_runtime_grid(page, timeout=10)
        except Exception:  # noqa: BLE001 - early grid may be empty before boot
            early = read_runtime_grid(page)
        page.shot(SHOTS / "rc2-01-diagnostics.png")
        close_diagnostics(page)
    except Exception as error:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        evidence["diagnostics_error"] = f"{type(error).__name__}: {error}"
    evidence["runtime_grid_early"] = early

    wait_live(page, evidence)
    evidence["launch_to_live_s"] = round(time.time() - t0, 2)

    # Re-capture once live so the grid reflects the resolved interpreter and the
    # ready sidecar rather than the pre-boot '-' defaults.
    try:
        open_diagnostics(page)
        evidence["runtime_grid"] = wait_runtime_grid(page)
        page.shot(SHOTS / "rc2-01-diagnostics-live.png")
        close_diagnostics(page)
    except Exception as error:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        evidence["diagnostics_error_live"] = f"{type(error).__name__}: {error}"
    if not evidence.get("runtime_grid"):
        evidence["runtime_grid"] = early

    # B1: the studio opens with no project selected.
    click_text(page, ".ghost-button", "论文工作室", None)
    wait_for(lambda: page.js("!!document.querySelector('.thesis-overlay')"), 20, what="thesis overlay")
    evidence["thesis_open_no_project"] = page.js(
        "document.querySelector('.thesis-setup select')?.value || ''"
    )
    evidence["thesis_overlay_present"] = True
    page.shot(SHOTS / "rc2-02-studio-no-project.png")

    # B2: create a project from inside the studio, then the workspace.
    set_input(page, ".thesis-newproject input", PROJECT_NAME, None)
    click_text(page, ".thesis-newproject .chip", "新建项目", None)
    wait_for(
        lambda: page.js("document.querySelector('.thesis-setup select')?.value || ''")
        not in ("", None),
        30,
        what="project selected",
    )
    evidence["project_selected"] = page.js("document.querySelector('.thesis-setup select')?.value || ''")

    set_labeled_input(page, "标题", TITLE)
    click_text(page, ".thesis-actions .chip", "新建工作区", None)
    wait_for(
        lambda: page.js("document.querySelectorAll('.thesis-chapter').length") >= 10,
        60,
        what="chapter skeleton",
    )
    evidence["chapters"] = page.js("document.querySelectorAll('.thesis-chapter').length")
    page.shot(SHOTS / "rc2-03-chapters.png")

    # B3: write real content, save it.
    click_text(page, ".thesis-toolbar .chip", "查看 Markdown", None)
    wait_for(lambda: page.js("!!document.querySelector('.thesis-plain')"), 15, what="plain editor")
    set_textarea(page, ".thesis-plain", CHAPTER_TEXT)
    time.sleep(0.4)
    click_text(page, ".thesis-toolbar .chip.primary", "保存", None)
    wait_for(lambda: page.js("!!document.querySelector('.thesis-notice.ok')"), 30, what="save notice")
    evidence["save_notice"] = page.js(
        "document.querySelector('.thesis-notice.ok')?.textContent || ''"
    )

    # C1: real Crossref search.
    click_text(page, ".thesis-tabs .tab", "文献", None)
    wait_for(lambda: page.js("!!document.querySelector('.thesis-works')"), 15, what="literature tab")
    click_text(page, ".thesis-row .chip.primary", "检索", None)
    wait_for(
        lambda: page.js("document.querySelectorAll('.thesis-works li').length > 0"),
        120,
        what="crossref results",
    )
    evidence["works"] = page.js(
        "[...document.querySelectorAll('.thesis-works li')].slice(0,3).map(n=>({"
        "title: n.querySelector('strong')?.textContent || '',"
        "meta: n.querySelector('.thesis-meta')?.textContent || '',"
        "pill: n.querySelector('.pill')?.textContent || '',"
        "prov: n.querySelector('.thesis-prov')?.textContent || ''}))"
    )
    page.shot(SHOTS / "rc2-04-literature.png")

    # C2: real DOCX export.
    click_text(page, ".thesis-tabs .tab", "导出", None)
    wait_for(lambda: page.js("!!document.querySelector('.thesis-body')"), 15, what="export tab")
    click_text(page, ".thesis-body .chip.primary", "生成 Word 文档", None)
    wait_for(lambda: page.js("!!document.querySelector('.thesis-export')"), 120, what="export card")
    evidence["export"] = page.js(
        "(() => {const card=document.querySelector('.thesis-export');"
        "return {head: card.children[0]?.textContent || '',"
        "path: card.children[1]?.textContent || '',"
        "sha: card.children[2]?.textContent || ''};})()"
    )
    page.shot(SHOTS / "rc2-05-export.png")


def verify_docx(evidence: dict) -> None:
    exported = (evidence.get("export") or {}).get("path", "")
    docx_file = Path(exported) if exported else None
    if docx_file and docx_file.exists():
        evidence["docx_exists"] = True
        evidence["docx_bytes"] = docx_file.stat().st_size
        evidence["docx_sha256"] = sha256_file(docx_file)
        evidence["docx_path"] = str(docx_file)
        try:
            import docx  # type: ignore

            document = docx.Document(str(docx_file))
            evidence["docx_opens"] = True
            evidence["docx_paragraphs"] = len(document.paragraphs)
        except Exception as error:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            evidence["docx_opens"] = False
            evidence["docx_open_error"] = f"{type(error).__name__}: {error}"
    else:
        evidence["docx_exists"] = False


def drive_phase2(page: Page, evidence: dict) -> None:
    wait_live(page, evidence)
    click_text(page, ".ghost-button", "论文工作室", None)
    wait_for(lambda: page.js("!!document.querySelector('.thesis-overlay')"), 20, what="thesis overlay")
    # The project created in phase 1 must be listed after a restart.
    wait_for(
        lambda: page.js(
            "[...document.querySelectorAll('.thesis-setup select option')].some(o=>(o.textContent||'').trim()==%s)"
            % json.dumps(PROJECT_NAME)
        ),
        30,
        what="persisted project option",
    )
    select_option_by_text(page, ".thesis-setup select", PROJECT_NAME)
    click_text(page, ".thesis-actions .chip", "载入", None)
    wait_for(
        lambda: page.js("document.querySelectorAll('.thesis-chapter').length") >= 10,
        60,
        what="chapters after restart",
    )
    evidence["chapters_after_restart"] = page.js("document.querySelectorAll('.thesis-chapter').length")
    click_text(page, ".thesis-toolbar .chip", "查看 Markdown", None)
    wait_for(lambda: page.js("!!document.querySelector('.thesis-plain')"), 15, what="plain editor")
    body = read_textarea(page, ".thesis-plain")
    evidence["body_after_restart"] = body
    evidence["body_persisted"] = CHAPTER_TEXT.strip() in body
    page.shot(SHOTS / "rc2-06-restart-content.png")


def db_rows(evidence: dict) -> None:
    db = Path(os.environ["APPDATA"]) / "com.researchforge.desktop" / "sidecar" / "researchforge.db"
    if not db.exists():
        evidence["db"] = {"path": str(db), "present": False}
        return
    rows = {"path": str(db), "present": True}
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
        for table in ("thesis_projects", "thesis_chapters", "thesis_documents"):
            try:
                rows[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.Error as error:
                rows[table] = f"error: {error}"
    evidence["db"] = rows


def finalize(evidence: dict) -> int:
    db_rows(evidence)
    evidence["ai_writing"] = {
        "status": "BLOCKED",
        "reason": "F6 thesis AI-writing call chain is implemented (ThesisWriter -> shared DeepSeek provider), but DEEPSEEK_API_KEY is not set in the acceptance environment; real e2e not exercised.",
    }
    evidence["ok"] = bool(
        evidence.get("thesis_open_no_project") == ""
        and evidence.get("thesis_overlay_present")
        and evidence.get("project_selected")
        and evidence.get("chapters", 0) >= 10
        and evidence.get("body_persisted")
        and evidence.get("works")
        and evidence.get("docx_exists")
        and evidence.get("docx_opens")
        and "error_phase1" not in evidence
        and "error_phase2" not in evidence
    )
    save_evidence(evidence)
    print(json.dumps(
        {
            "ok": evidence["ok"],
            "live_s": evidence.get("launch_to_live_s"),
            "python": (evidence.get("runtime_grid") or {}).get("Python 路径"),
            "version": (evidence.get("runtime_grid") or {}).get("Python 版本"),
            "source": (evidence.get("runtime_grid") or {}).get("解释器来源"),
            "docx_sha256": evidence.get("docx_sha256"),
            "error_phase1": evidence.get("error_phase1"),
            "error_phase2": evidence.get("error_phase2"),
        },
        ensure_ascii=False,
    ))
    return 0 if evidence["ok"] else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", type=int, choices=(1, 2))
    parser.add_argument("--port", type=int)
    parser.add_argument("--finalize", action="store_true")
    parser.add_argument("--t0", type=float, default=0.0)
    args = parser.parse_args()

    for root in (SHOTS, EVIDENCE.parent):
        root.mkdir(parents=True, exist_ok=True)
    evidence = load_evidence()
    evidence.setdefault("steps", {})
    evidence["env_rf_keys"] = [k for k in os.environ if k.startswith("RF_")]

    if args.finalize:
        return finalize(evidence)

    if args.phase == 1:
        try:
            page = connect(args.port)
            drive_phase1(page, evidence, args.t0)
        except Exception as error:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            evidence["error_phase1"] = f"{type(error).__name__}: {error}"
        verify_docx(evidence)
        save_evidence(evidence)
        print(json.dumps({"phase": 1, "ok": "error_phase1" not in evidence,
                          "error": evidence.get("error_phase1")}, ensure_ascii=False))
        return 0 if "error_phase1" not in evidence else 1

    if args.phase == 2:
        try:
            page = connect(args.port)
            drive_phase2(page, evidence)
        except Exception as error:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            evidence["error_phase2"] = f"{type(error).__name__}: {error}"
        save_evidence(evidence)
        print(json.dumps({"phase": 2, "ok": "error_phase2" not in evidence,
                          "error": evidence.get("error_phase2")}, ensure_ascii=False))
        return 0 if "error_phase2" not in evidence else 1

    parser.error("provide --phase 1/2 or --finalize")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
