"""Capture the running desktop UI through the WebView2 DevTools protocol.

`PrintWindow` cannot see WebView2 pixels (the webview is composited through
DirectComposition), so the window screenshot comes from the webview itself:
WebView2 exposes a CDP endpoint when started with
`WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=<port>`.

The capture is therefore the *real rendered UI* of the real bundle, plus the
console/exception log used to prove there is no fatal frontend error.

Usage:
    python desktop/scripts/capture-cdp.py --port 9222 --out evidence/screenshots/app.png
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


def targets(port: int) -> list[dict]:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10) as response:
        return json.loads(response.read().decode())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=9222)
    parser.add_argument("--out", default="evidence/screenshots/app.png")
    parser.add_argument("--settle", type=float, default=2.5)
    parser.add_argument(
        "--scroll", type=float, default=0.0, help="scroll Y offset before the shot"
    )
    args = parser.parse_args()

    deadline = time.time() + 30
    page = None
    while time.time() < deadline:
        try:
            for candidate in targets(args.port):
                if candidate.get("type") == "page":
                    page = candidate
                    break
        except Exception:  # noqa: BLE001 - port not up yet
            page = None
        if page:
            break
        time.sleep(0.5)
    if not page:
        print("no page target on the CDP port", file=sys.stderr)
        return 2

    print(f"target: {page.get('title')!r} {page.get('url')!r}")
    messages: list[dict] = []
    with connect(page["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024) as ws:
        def call(method: str, params: dict | None = None, ident: int = 1) -> dict:
            ws.send(json.dumps({"id": ident, "method": method, "params": params or {}}))
            while True:
                payload = json.loads(ws.recv())
                if payload.get("id") == ident:
                    return payload

        call("Runtime.enable", ident=1)
        call("Log.enable", ident=2)
        call("Page.enable", ident=3)
        time.sleep(args.settle)

        if args.scroll:
            call(
                "Runtime.evaluate",
                {"expression": f"window.scrollTo(0,{args.scroll})", "awaitPromise": False},
                ident=4,
            )
            time.sleep(0.6)

        probe = call(
            "Runtime.evaluate",
            {
                "expression": (
                    "JSON.stringify({text: document.body.innerText.length,"
                    " title: document.title,"
                    " tabs: [...document.querySelectorAll('.tab')].map(t => t.innerText),"
                    " banners: [...document.querySelectorAll('.replay-banner')].map(t => t.innerText.slice(0,80)),"
                    " errors: window.__rfErrors || null})"
                ),
                "returnByValue": True,
            },
            ident=5,
        )
        print("page probe:", probe.get("result", {}).get("result", {}).get("value"))

        shot = call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False}, ident=6)
        data = shot.get("result", {}).get("data")
        if not data:
            print("screenshot failed", json.dumps(shot)[:400], file=sys.stderr)
            return 3

        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(base64.b64decode(data))
        print(f"saved {out} ({out.stat().st_size} bytes)")

        # Drain whatever console noise arrived while the page was live.
        try:
            ws.settimeout(0.4)
            while True:
                messages.append(json.loads(ws.recv()))
        except Exception:  # noqa: BLE001 - nothing left in the buffer
            pass

    problems = [
        m
        for m in messages
        if m.get("method") in {"Runtime.exceptionThrown", "Log.entryAdded", "Runtime.consoleAPICalled"}
        and (
            m.get("method") == "Runtime.exceptionThrown"
            or m.get("params", {}).get("entry", {}).get("level") in {"error", "warning"}
            or m.get("params", {}).get("type") in {"error", "warning"}
        )
    ]
    print(f"console/exceptions: {len(problems)}")
    for item in problems[:12]:
        print(" -", json.dumps(item)[:300])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
