import json, os, subprocess, sys, time, urllib.request
REPO = r"E:\ResearchForge"
EXE = REPO + r"\apps\desktop\src-tauri\target\release\researchforge-desktop.exe"
sys.path.insert(0, REPO + r"\apps\desktop\scripts")
from p1_live_gate import Page
import websockets.sync.client as ws_client

port = 9900 + (int(time.time()) % 50)
state = REPO + r"\.tools\focus-state"; projects = REPO + r"\.tools\focus-projects"
os.makedirs(state, exist_ok=True); os.makedirs(projects, exist_ok=True)
env = dict(os.environ)
env.update({
    "RF_WORKSPACES_ROOT": REPO + r"\workspaces",
    "RF_STATE_DIR": state,
    "RF_PROJECTS_ROOT": projects,
    "RF_WEBVIEW_DATA_DIR": REPO + r"\.tools\webview2",
    "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": f"--remote-debugging-port={port}",
    "OPENHANDS_SUPPRESS_BANNER": "1",
    "RF_RESEARCH_LITERATURE": "off",
    "PYTHONPATH": REPO,
    "PYTHONIOENCODING": "utf-8",
})
log = open(REPO + r"\evidence\logs\focus_app.log", "w", encoding="utf-8")
proc = subprocess.Popen([EXE], env=env, cwd=REPO, stdout=log, stderr=subprocess.STDOUT)
try:
    deadline = time.time() + 60
    url = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as resp:
                targets = json.loads(resp.read())
            for t in targets:
                if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                    url = t["webSocketDebuggerUrl"]; break
        except Exception:
            time.sleep(0.5)
        if url: break
    if not url:
        print(json.dumps({"error": "no target"})); sys.exit(1)
    ws = ws_client.connect(url, max_size=64*1024*1024)
    page = Page(ws, {}, [1])
    page.call("Runtime.enable"); page.call("Page.enable")
    for _ in range(60):
        if page.js("!!document.querySelector('.ghost-button')"): break
        time.sleep(1)
    # Replicate p7_ux_gate: create a project via a programmatic click first.
    page.js("""(() => {
      const input = document.querySelector('.live-form .live-row input');
      const button = [...document.querySelectorAll('.live-form .ghost-button')].find((b) => b.textContent.trim() === '新建项目');
      if (input && button) { input.value = 'UX probe'; input.dispatchEvent(new Event('input', {bubbles:true})); button.click(); return 'clicked'; }
      return 'missing';
    })()""")
    time.sleep(2.5)
    def style_of(sel):
        return page.js("""(() => {
          const b = document.querySelector(%s);
          if (!b) return null;
          b.focus();
          const s = getComputedStyle(b);
          return {cls: b.className, tag: b.tagName, outline: s.outlineWidth+' '+s.outlineStyle, shadow: s.boxShadow, active: document.activeElement===b};
        })()""" % json.dumps(sel))
    out = {
      "first_button": style_of("button"),
      "first_ghost": style_of(".ghost-button"),
      "chip_button": style_of(".status-chip.diag"),
    }
    page.call("Input.dispatchKeyEvent", params={"type":"rawKeyDown","key":"Tab","code":"Tab","windowsVirtualKeyCode":9})
    page.call("Input.dispatchKeyEvent", params={"type":"keyUp","key":"Tab","code":"Tab","windowsVirtualKeyCode":9})
    time.sleep(0.3)
    out["after_tab"] = page.js("""(() => {
      const a = document.activeElement;
      if (!a) return null;
      const s = getComputedStyle(a);
      return {tag: a.tagName, cls: a.className, outline: s.outlineWidth+' '+s.outlineStyle, shadow: s.boxShadow};
    })()""")
    print(json.dumps(out, ensure_ascii=False))
finally:
    proc.terminate()
    try: proc.wait(timeout=15)
    except Exception: proc.kill()
