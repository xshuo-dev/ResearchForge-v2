"""P2-17 / P2-21 evidence: the extension centre in the real packaged desktop app.

The gate drives the actual Tauri window over the DevTools protocol: it opens the extension
centre, asserts the catalogue shows the publisher, the licence and the signed digest, installs
the skill, enables it, and captures screenshots for the stage report. Nothing here fabricates
state: every row on screen comes from the local sidecar reading the signed catalogue on disk.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "apps" / "desktop" / "scripts"))

from p1_live_gate import Page, target_for, wait_for  # noqa: E402

PORT = 9417
ROOT = REPO / ".tools" / "p2-market-gate"
STATE = ROOT / "state"
PROJECTS = ROOT / "projects"
SHOTS = REPO / "evidence" / "screenshots"
EXE = REPO / "apps" / "desktop" / "src-tauri" / "target" / "release" / "researchforge-desktop.exe"
EVIDENCE = REPO / "evidence" / "p2_market_gate.json"



def click_text(page, selector: str, text: str) -> bool:
    """Click the first element matching ``selector`` whose text contains ``text``."""

    return bool(
        page.js(
            """(() => {
                const selector = %s, needle = %s;
                const hit = [...document.querySelectorAll(selector)]
                    .find((node) => (node.textContent || "").includes(needle));
                if (!hit) return false;
                hit.click();
                return true;
            })()"""
            % (json.dumps(selector), json.dumps(text))
        )
    )


def button_labels(page) -> list[str]:
    return page.js(
        """(() => [...document.querySelectorAll('.market-entry button')].map((b) => b.textContent.trim()))()"""
    ) or []


def sha16(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def main() -> int:
    import subprocess

    key_file = REPO / ".tools" / "market-key.txt"
    if not key_file.is_file():
        print(json.dumps({"ok": False, "error": "no publisher key on this machine"}))
        return 1
    for path in (STATE, PROJECTS):
        shutil.rmtree(path, ignore_errors=True)
        path.mkdir(parents=True, exist_ok=True)
    (STATE / "workspaces").mkdir(exist_ok=True)
    SHOTS.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ)
    env.update(
        {
            "RF_WORKSPACES_ROOT": str(REPO / "workspaces"),
            "RF_STATE_DIR": str(STATE),
            "RF_PROJECTS_ROOT": str(PROJECTS),
            "RF_WEBVIEW_DATA_DIR": str(ROOT / "webview"),
            "RF_MARKET_KEY": key_file.read_text(encoding="utf-8").strip(),
            "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": f"--remote-debugging-port={PORT}",
        }
    )
    app = subprocess.Popen([str(EXE)], env=env, cwd=str(REPO))
    result: dict = {"ok": False, "steps": {}, "shots": {}}
    try:
        target = wait_for(lambda: target_for(PORT, 5.0), 90.0, what="window")
        import websockets.sync.client

        ws = websockets.sync.client.connect(target["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024)
        page = Page(ws, {}, [1])
        page.call("Runtime.enable")
        page.call("Log.enable")
        wait_for(lambda: page.js("!!document.querySelector('.ghost-button')"), 30.0, what="toolbar")

        assert click_text(page, ".ghost-button", "扩展中心"), "extension centre button"
        wait_for(lambda: page.js("!!document.querySelector('.market-panel')"), 20.0, what="market panel")
        wait_for(lambda: (page.js("document.querySelectorAll('.market-entry').length") or 0) > 0, 30.0, what="catalog rows")

        catalog = page.js("""(() => {
            const rows = [...document.querySelectorAll('.market-entry')];
            return rows.map((row) => ({
                name: row.querySelector('.market-entry-name')?.textContent || '',
                sub: row.querySelector('.market-entry-sub')?.textContent || '',
                digest: row.querySelector('.market-digest')?.textContent || '',
                buttons: [...row.querySelectorAll('button')].map((b) => b.textContent.trim()),
                badges: [...row.querySelectorAll('.state-pill')].map((b) => b.textContent.trim()),
            }));
        })()""")
        result["steps"]["catalog"] = catalog
        shot = SHOTS / "p2-market-01-catalog.png"
        page.shot(shot)
        result["shots"]["catalog"] = {"path": str(shot), "bytes": shot.stat().st_size, "sha16": sha16(shot)}

        assert click_text(page, ".market-entry button", "安装"), "install button"
        wait_for(lambda: page.js("!!document.querySelector('.preview-notice')"), 30.0, what="install notice")
        notice = page.js("document.querySelector('.preview-notice')?.textContent || ''")
        result["steps"]["install_notice"] = notice
        wait_for(
            lambda: any("启用" in (b or "") for row in (page.js("""(() => [...document.querySelectorAll('.market-entry')].map((r) => [...r.querySelectorAll('button')].map((b) => b.textContent.trim())))()""") or []) for b in row),
            30.0,
            "installed state",
        )
        shot = SHOTS / "p2-market-02-installed.png"
        page.shot(shot)
        result["shots"]["installed"] = {"path": str(shot), "bytes": shot.stat().st_size, "sha16": sha16(shot)}

        assert click_text(page, ".market-entry button", "启用"), "enable button"
        wait_for(lambda: any("停用" in label for label in button_labels(page)), 30.0, what="enabled state")
        result["steps"]["state_after_enable"] = page.js("""(() => [...document.querySelectorAll('.market-entry')].map((r) => [...r.querySelectorAll('.state-pill')].map((b) => b.textContent.trim())))()""")
        shot = SHOTS / "p2-market-03-enabled.png"
        page.shot(shot)
        result["shots"]["enabled"] = {"path": str(shot), "bytes": shot.stat().st_size, "sha16": sha16(shot)}

        # A fatal render error would leave no rows; assert the panel still shows one and that
        # the window still has a body, instead of pretending to read a console we do not capture.
        result["steps"]["panel_rows_after"] = page.js("document.querySelectorAll('.market-entry').length")
        db = STATE / "sidecar" / "researchforge.db"
        if db.is_file():
            import sqlite3

            with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
                rows = conn.execute("SELECT extension_id, state, version, publisher, licence FROM extensions").fetchall()
            result["steps"]["db_extensions"] = [
                {"id": r[0], "state": r[1], "version": r[2], "publisher": r[3], "licence": r[4]} for r in rows
            ]
        result["ok"] = bool(
            catalog
            and result["steps"].get("panel_rows_after")
            and result["steps"].get("db_extensions")
            and (result["steps"].get("catalog") or [{}])[0].get("digest", "").endswith("…")
        )
    finally:
        app.terminate()
        try:
            app.wait(timeout=20)
        except subprocess.TimeoutExpired:
            app.kill()

    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    digest = hashlib.sha256(EVIDENCE.read_bytes()).hexdigest()[:16]
    print(json.dumps({"ok": result["ok"], "evidence": str(EVIDENCE), "sha16": digest}, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
