"""Drive the running desktop UI through CDP and capture the P0-C evidence set.

Each screenshot is the real WebView2 rendering of the real bundle, reading the
real `execution.log` files written by P0-B. Nothing is stubbed: the clicks go
through the same React handlers a user would trigger.

Usage:
    python desktop/scripts/capture-scenarios.py --port 9222 --outdir evidence/screenshots
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import time
import urllib.request
from pathlib import Path

from websockets.sync.client import connect


class Page:
    def __init__(self, ws) -> None:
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
        if payload.get("method") in {
            "Runtime.exceptionThrown",
            "Log.entryAdded",
            "Runtime.consoleAPICalled",
        }:
            self.problems.append(payload)

    def drain(self, seconds: float = 0.5) -> None:
        """Collect any messages already queued on the socket."""
        deadline = time.time() + seconds
        while time.time() < deadline:
            try:
                payload = json.loads(self.ws.recv(timeout=0.2))
            except TimeoutError:
                continue
            except Exception:  # noqa: BLE001 - buffer empty or socket closed
                return
            self._note(payload)

    def js(self, expression: str):
        result = self.call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
        )
        return result.get("result", {}).get("result", {}).get("value")

    def shot(self, path: Path) -> None:
        data = self.call("Page.captureScreenshot", {"format": "png"}).get("result", {}).get("data")
        if not data:
            raise RuntimeError(f"screenshot failed for {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(data))
        print(f"  saved {path.name} ({path.stat().st_size} bytes)")


CLICK_RUN = """
(() => {
  const item = [...document.querySelectorAll('.run-item')].find(
    (node) => node.innerText.includes(%r)
  );
  if (!item) return 'no-run';
  item.click();
  return 'clicked';
})()
"""

CLICK_TAB = """
(() => {
  const tab = [...document.querySelectorAll('.tab')].find((node) => node.innerText.trim() === %r);
  if (!tab) return 'no-tab';
  tab.click();
  return 'clicked';
})()
"""

CLICK_FILE = """
(() => {
  const node = [...document.querySelectorAll('button, .file-row, .artifact-chip, .tree-row')].find(
    (element) => element.innerText && element.innerText.includes(%r)
  );
  if (!node) return 'no-file';
  node.click();
  return 'clicked';
})()
"""


def find_page(port: int) -> dict:
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as response:
                for candidate in json.loads(response.read().decode()):
                    if candidate.get("type") == "page":
                        return candidate
        except Exception:  # noqa: BLE001 - port not ready
            pass
        time.sleep(0.5)
    raise SystemExit("no CDP page target")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=9222)
    parser.add_argument("--outdir", default="evidence/screenshots")
    args = parser.parse_args()
    outdir = Path(args.outdir)

    page = find_page(args.port)
    print(f"target: {page.get('title')!r} {page.get('url')!r}")

    with connect(page["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024) as ws:
        control = Page(ws)
        control.call("Runtime.enable")
        control.call("Log.enable")
        control.call("Page.enable")
        time.sleep(2.0)

        state = control.js(
            "JSON.stringify({run: document.querySelector('.run-title,h1')?.innerText,"
            " tabs: [...document.querySelectorAll('.tab')].map(t => t.innerText.trim())})"
        )
        print("initial:", state)

        print("1) conversation view")
        control.shot(outdir / "app-01-conversation.png")

        for label, name, tab in [
            ("执行轨迹", "app-02-timeline.png", "执行轨迹"),
            ("工具调用", "app-03-tool-calls.png", "工具调用"),
            ("原始日志", "app-04-raw-log.png", "原始日志"),
        ]:
            print(f"2) {label}")
            print("   ", control.js(CLICK_TAB % tab))
            time.sleep(1.2)
            control.shot(outdir / name)

        print("3) back to conversation")
        control.js(CLICK_TAB % "会话")
        time.sleep(0.8)

        for target, name, note in [
            ("dataset.csv", "app-05-preview-csv.png", "csv"),
            ("result.png", "app-06-preview-png.png", "png"),
            ("report.md", "app-07-preview-md.png", "markdown"),
            ("generate_analysis.py", "app-08-preview-py.png", "python"),
        ]:
            print(f"4) preview {note}")
            click = control.js(CLICK_FILE % target)
            print("   ", click, target)
            if click != "clicked":
                continue
            time.sleep(1.2)
            kind = control.js(
                "(() => { const o = document.querySelector('.overlay, .preview-overlay');"
                " return o ? o.innerText.slice(0, 120) : 'no-overlay'; })()"
            )
            print("   overlay:", str(kind)[:120].replace("\n", " "))
            control.shot(outdir / name)
            control.js("(() => { document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'})); return 'esc'; })()")
            time.sleep(0.6)

        print("5) stop control refusal")
        control.js(CLICK_TAB % "会话")
        time.sleep(0.4)
        stopped = control.js(
            "(() => { const b = [...document.querySelectorAll('button')].find(x => x.innerText.trim() === '停止任务');"
            " if (!b) return 'no-button'; b.click(); return 'clicked'; })()"
        )
        print("   ", stopped)
        time.sleep(1.5)
        toast = control.js(
            "(() => { const t = document.querySelector('.toast'); return t ? t.innerText : 'no-toast'; })()"
        )
        print("   toast:", str(toast)[:160].replace("\n", " "))
        control.shot(outdir / "app-09-stop-refused.png")

        control.drain(0.6)

    problems = [
        p
        for p in control.problems
        if p.get("method") == "Runtime.exceptionThrown"
        or p.get("params", {}).get("entry", {}).get("level") == "error"
        or p.get("params", {}).get("type") == "error"
    ]
    print(f"console errors: {len(problems)}")
    for item in problems[:10]:
        print(" -", json.dumps(item)[:240])
    Path("evidence").mkdir(exist_ok=True)
    Path("evidence/p0c_ui_console.json").write_text(
        json.dumps(
            {
                "captured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "total_events": len(control.problems),
                "errors": problems,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
