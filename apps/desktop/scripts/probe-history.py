"""Verify the local history survives an application restart.

Run once per app launch: it reads the history panel the UI actually renders and
records the open counts, so a later restart showing a higher count proves the
JSON store was reloaded rather than rebuilt in memory.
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

PROBE = """
(() => {
  const items = [...document.querySelectorAll('.history-item, .history li, .sidebar .history-entry')];
  return JSON.stringify({
    history: items.map((n) => n.innerText.replace(/\\s+/g, ' ').trim()),
    sidebarText: (document.querySelector('.sidebar')?.innerText || '').slice(0, 600),
    runCount: document.querySelectorAll('.run-item').length,
  });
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
        except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            pass
        time.sleep(0.5)
    raise SystemExit("no CDP page target")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=9222)
    parser.add_argument("--label", default="run")
    parser.add_argument("--out", default="evidence/screenshots/app-10-history-restored.png")
    args = parser.parse_args()

    page = find_page(args.port)
    with connect(page["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024) as ws:
        counter = {"id": 0}

        def call(method: str, params: dict | None = None) -> dict:
            counter["id"] += 1
            ws.send(json.dumps({"id": counter["id"], "method": method, "params": params or {}}))
            while True:
                payload = json.loads(ws.recv())
                if payload.get("id") == counter["id"]:
                    return payload

        call("Runtime.enable")
        call("Page.enable")
        time.sleep(3.0)
        probe = call(
            "Runtime.evaluate",
            {"expression": PROBE, "returnByValue": True},
        )
        value = probe.get("result", {}).get("result", {}).get("value")
        data = json.loads(value)
        print(f"[{args.label}] runs={data['runCount']}")
        for line in data["history"]:
            print("   history:", line)

        data_png = call("Page.captureScreenshot", {"format": "png"})["result"]["data"]
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(base64.b64decode(data_png))
        print(f"saved {out} ({out.stat().st_size} bytes)")

    evidence = Path("evidence/p0c_history_restore.json")
    previous = json.loads(evidence.read_text(encoding="utf-8")) if evidence.exists() else {"probes": []}
    previous["probes"].append({"label": args.label, "captured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **data})
    evidence.write_text(json.dumps(previous, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
