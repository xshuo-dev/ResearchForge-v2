"""Which browser-use release stops pinning click/mcp/google-auth/typing-extensions?"""
import json
import urllib.request

PIN_OF_INTEREST = ("click", "mcp", "google-auth", "typing-extensions", "anyio", "openai")

data = json.load(urllib.request.urlopen("https://pypi.org/pypi/browser-use/json", timeout=60))
from pip._vendor.packaging.version import Version

versions = []
for raw, files in data["releases"].items():
    if not files:
        continue
    try:
        v = Version(raw)
    except Exception:  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        continue
    if v.is_prerelease:
        continue
    if v < Version("0.8.0"):
        continue
    versions.append((v, raw))
versions.sort()

for v, raw in versions:
    try:
        meta = json.load(
            urllib.request.urlopen(f"https://pypi.org/pypi/browser-use/{raw}/json", timeout=60)
        )
    except Exception as exc:  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        print(raw, "ERR", exc)
        continue
    rd = meta["info"].get("requires_dist") or []
    pins = []
    for r in rd:
        low = r.lower()
        if "; extra" in low:
            continue
        for pkg in PIN_OF_INTEREST:
            if low.startswith(pkg) and "==" in low.split(";")[0]:
                pins.append(r.split(";")[0].strip())
    wheel = [f["filename"] for f in meta["urls"] if f["filename"].endswith(".whl")]
    print(f"{raw:12s} deps={len(rd):3d} wheel={'yes' if wheel else 'NO '} hard_pins={pins}")
