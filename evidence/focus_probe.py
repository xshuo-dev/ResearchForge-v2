import json, sys, time
sys.path.insert(0, r"E:\ResearchForge\apps\desktop\scripts")
from p1_live_gate import Page, target_for
import websockets.sync.client as ws_client

port = int(sys.argv[1])
target = target_for(port, timeout=90)
ws = ws_client.connect(target["webSocketDebuggerUrl"], max_size=64*1024*1024)
page = Page(ws, {}, [1])
page.call("Runtime.enable")
page.call("Page.enable")
# wait for topbar
for _ in range(90):
    if page.js("!!document.querySelector('.ghost-button')"): break
    time.sleep(1)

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
# keyboard Tab test
page.call("Input.dispatchKeyEvent", type="rawKeyDown", key="Tab", code="Tab", windowsVirtualKeyCode=9)
page.call("Input.dispatchKeyEvent", type="keyUp", key="Tab", code="Tab", windowsVirtualKeyCode=9)
time.sleep(0.3)
out["after_tab"] = page.js("""(() => {
  const a = document.activeElement;
  if (!a) return null;
  const s = getComputedStyle(a);
  return {tag: a.tagName, cls: a.className, outline: s.outlineWidth+' '+s.outlineStyle, shadow: s.boxShadow};
})()""")
print(json.dumps(out, ensure_ascii=False))
