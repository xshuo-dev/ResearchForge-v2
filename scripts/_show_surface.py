import json
from pathlib import Path

d = json.loads(Path(r"E:\ResearchForge\evidence\p0b_sdk_surface.json").read_text(encoding="utf-8"))

print("=== openhands.sdk exports ===")
print(", ".join(d["modules"]["openhands.sdk"]["exports"]))
print("\n=== openhands.sdk classes ===")
for name, meta in (d["modules"]["openhands.sdk"].get("classes") or {}).items():
    print(f"{name}: {meta.get('init_signature','')[:260]}")
print("\n=== tools exports ===")
print(", ".join(d["modules"]["openhands.tools"]["exports"]))
print("\n=== bash / think import errors ===")
print(d["modules"]["openhands.tools.bash"])
print(d["modules"]["openhands.tools.think"])
print("\n=== terminal module ===")
print(json.dumps(d["modules"]["openhands.tools.terminal"], indent=1)[:2500])
print("\n=== event classes ===")
for name, meta in (d.get("event_classes") or {}).items():
    print(f"{name:32s} bases={meta['bases']} fields={meta['fields'][:12]}")
