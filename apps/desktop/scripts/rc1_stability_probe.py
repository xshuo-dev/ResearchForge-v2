"""Minimal CDP probe for the RC1 stability watch.

Connects to the already-running app and reports whether the sidecar is live and
what the topbar status chips say. Read-only: it never launches or stops anything.
"""
import json
import sys

sys.path.insert(0, r"E:\ResearchForge\apps\desktop\scripts")
from p1_live_gate import Page, target_for  # noqa: E402
import websockets.sync.client as ws_client  # noqa: E402

port = int(sys.argv[1])
target = target_for(port, timeout=15)
ws = ws_client.connect(target["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024)
page = Page(ws, {}, [1])
page.call("Runtime.enable")
chips = page.js("[...document.querySelectorAll('.topbar-right .status-chip')].map(n=>n.textContent.trim())") or []
live = any("\u5b9e\u65f6\u6267\u884c\u5df2\u8fde\u63a5" in c for c in chips)
print(json.dumps({"live": live, "chips": chips}, ensure_ascii=False))
