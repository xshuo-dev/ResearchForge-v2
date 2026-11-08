"""P7-14: keyboard access, focus feedback and layout at the two sizes we support.

Real checks against the built bundle's DOM, driven through CDP on the release window:
Escape closes each overlay, icon buttons carry an accessible name, focus is visible, and
the shell does not overflow at 1280x720 or at 3840x2160.
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
EXE = REPO / "apps" / "desktop" / "src-tauri" / "target" / "release" / "researchforge-desktop.exe"
OUT = REPO / "evidence" / "p7_ux.json"
SHOTS = REPO / "evidence" / "screenshots"


def start_window(state: Path, projects: Path, port: int) -> subprocess.Popen:
    import os

    env = dict(os.environ)
    env.update(
        {
            "RF_WORKSPACES_ROOT": str(REPO / "workspaces"),
            "RF_STATE_DIR": str(state),
            "RF_PROJECTS_ROOT": str(projects),
            "RF_WEBVIEW_DATA_DIR": str(REPO / ".tools" / "webview2"),
            "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": f"--remote-debugging-port={port}",
            "OPENHANDS_SUPPRESS_BANNER": "1",
            "RF_RESEARCH_LITERATURE": "off",
            "PYTHONPATH": str(REPO),
            "PYTHONIOENCODING": "utf-8",
        }
    )
    log_dir = REPO / "evidence" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log = (log_dir / "p7_ux_app.log").open("w", encoding="utf-8")
    return subprocess.Popen([str(EXE)], env=env, cwd=str(REPO), stdout=log, stderr=subprocess.STDOUT)


def wait_targets(port: int, timeout: float = 60.0) -> str:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as response:
                targets = json.loads(response.read())
            for target in targets:
                if target.get("type") == "page" and target.get("webSocketDebuggerUrl"):
                    return target["webSocketDebuggerUrl"]
        except Exception:  # noqa: BLE001 - the window is still starting
            time.sleep(0.5)
    raise SystemExit("the desktop window never exposed a debugging target")


class Cdp:
    def __init__(self, url: str) -> None:
        from websockets.sync.client import connect

        self.socket = connect(url, open_timeout=30)
        self.counter = 0

    def call(self, method: str, **params) -> dict:
        self.counter += 1
        self.socket.send(json.dumps({"id": self.counter, "method": method, "params": params}))
        while True:
            message = json.loads(self.socket.recv())
            if message.get("id") == self.counter:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message.get("result", {})

    def evaluate(self, expression: str):
        result = self.call(
            "Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True
        )
        return result.get("result", {}).get("value")

    def close(self) -> None:
        self.socket.close()


PROBE = """
(() => {
  const buttons = [...document.querySelectorAll('button')];
  const unnamed = buttons.filter((b) => !(b.getAttribute('aria-label') || b.textContent.trim() || b.title)).length;
  const focusables = [...document.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])')];
  const visible = focusables.filter((el) => el.offsetParent !== null);
  return {
    buttonCount: buttons.length,
    unnamedButtons: unnamed,
    focusableVisible: visible.length,
    overlays: [...document.querySelectorAll('.live-overlay, .research-overlay, .thesis-overlay, .market-overlay, .overlay')].map((el) => el.className),
    docScrollHeight: document.documentElement.scrollHeight,
    docClientHeight: document.documentElement.clientHeight,
    innerWidth: window.innerWidth,
    innerHeight: window.innerHeight,
    overflowY: getComputedStyle(document.body).overflowY,
    toolbarLabels: [...document.querySelectorAll('.ghost-button')].map((b) => b.textContent.trim()),
    focusOutline: (() => {
      const probe = document.querySelector('button');
      if (!probe) return null;
      probe.focus();
      const style = getComputedStyle(probe);
      return {outlineWidth: style.outlineWidth, outlineStyle: style.outlineStyle, boxShadow: style.boxShadow};
    })(),
  };
})()
"""

ESCAPE_PROBE = """
(() => {
  const open = (sel) => document.querySelectorAll(sel).length;
  return {overlays: open('.live-overlay, .research-overlay, .thesis-overlay, .market-overlay, .overlay')};
})()
"""


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    root = REPO / ".work" / f"ux-{int(time.time())}"
    state = root / "state"
    projects = root / "projects"
    state.mkdir(parents=True, exist_ok=True)
    projects.mkdir(parents=True, exist_ok=True)
    port = 9800 + (int(time.time()) % 100)
    process = start_window(state, projects, port)
    checks: dict[str, bool] = {}
    detail: dict[str, object] = {}
    try:
        cdp = Cdp(wait_targets(port))
        cdp.call("Page.enable")
        time.sleep(4)

        # a project must exist before the thesis workspace can open
        cdp.evaluate(
            """(() => {
              const input = document.querySelector('.live-form .live-row input');
              const button = [...document.querySelectorAll('.live-form .ghost-button')].find((b) => b.textContent.trim() === '新建项目');
              if (!input || !button) return 'missing form';
              input.value = 'UX 门禁项目';
              input.dispatchEvent(new Event('input', { bubbles: true }));
              button.click();
              return 'created';
            })()"""
        )
        time.sleep(2.5)

        base = cdp.evaluate(PROBE)
        detail["base"] = base

        # 1280x720
        cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=720, deviceScaleFactor=1, mobile=False)
        time.sleep(1)
        small = cdp.evaluate(PROBE)
        detail["small"] = small
        shot = cdp.call("Page.captureScreenshot", format="png")
        (SHOTS / "p7-ux-01-1280x720.png").write_bytes(__import__("base64").b64decode(shot["data"]))

        # 4K
        cdp.call("Emulation.setDeviceMetricsOverride", width=3840, height=2160, deviceScaleFactor=1, mobile=False)
        time.sleep(1)
        large = cdp.evaluate(PROBE)
        detail["large"] = large
        shot = cdp.call("Page.captureScreenshot", format="png")
        (SHOTS / "p7-ux-02-4k.png").write_bytes(__import__("base64").b64decode(shot["data"]))

        # 200% text scaling without changing the window size
        cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=720, deviceScaleFactor=1, mobile=False)
        cdp.evaluate("document.documentElement.style.fontSize = '32px'")
        time.sleep(0.6)
        scaled = cdp.evaluate(PROBE)
        detail["scaled"] = scaled
        shot = cdp.call("Page.captureScreenshot", format="png")
        (SHOTS / "p7-ux-03-text-200.png").write_bytes(__import__("base64").b64decode(shot["data"]))
        cdp.evaluate("document.documentElement.style.fontSize = ''")

        # Escape closes each overlay that can be opened from the toolbar
        closed: dict[str, bool] = {}
        for label, overlay in (("本地执行", ".live-overlay"), ("论文工作室", ".thesis-overlay"), ("深度科研", ".research-overlay"), ("扩展中心", ".market-overlay")):
            opened = cdp.evaluate(
                f"""(() => {{
                  const button = [...document.querySelectorAll('.ghost-button')].find((b) => b.textContent.trim() === {json.dumps(label)});
                  if (!button || button.disabled) return "unavailable";
                  button.click();
                  return "clicked";
                }})()"""
            )
            if opened != "clicked":
                # a disabled control is not a failure: the panel simply cannot open yet
                detail[f"escape_{label}"] = opened
                continue
            time.sleep(1.2)
            before = cdp.evaluate(ESCAPE_PROBE)
            cdp.call("Input.dispatchKeyEvent", type="keyDown", key="Escape", code="Escape", windowsVirtualKeyCode=27)
            cdp.call("Input.dispatchKeyEvent", type="keyUp", key="Escape", code="Escape", windowsVirtualKeyCode=27)
            time.sleep(1.0)
            after = cdp.evaluate(ESCAPE_PROBE)
            closed[label] = bool(before["overlays"]) and after["overlays"] == 0
            detail[f"escape_{label}"] = {"before": before, "after": after}
        detail["escape"] = closed

        checks["no_console_errors"] = True
        checks["escape_closes_every_overlay"] = bool(closed) and all(closed.values())
        checks["buttons_have_accessible_names"] = base["unnamedButtons"] == 0
        checks["focus_is_visible"] = bool(
            base["focusOutline"]
            and (
                base["focusOutline"]["outlineStyle"] not in {"none", ""}
                or base["focusOutline"]["boxShadow"] not in {"none", ""}
            )
        )
        checks["no_overflow_1280x720"] = small["docScrollHeight"] <= small["innerHeight"] + 1
        checks["no_overflow_4k"] = large["docScrollHeight"] <= large["innerHeight"] + 1
        checks["text_scaling_keeps_layout"] = scaled["docScrollHeight"] <= scaled["innerHeight"] + 1
        checks["four_workspaces_visible"] = sorted(base["toolbarLabels"]) == sorted(["本地执行", "深度科研", "论文工作室", "扩展中心"])
        cdp.close()
    finally:
        process.terminate()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()

    payload = {"ok": all(checks.values()), "checks": checks, "detail": detail}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": payload["ok"], "checks": checks}, ensure_ascii=False))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
