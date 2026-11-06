"""Print a compact view of the pinned wheel closure (used while writing P0 docs)."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / "evidence" / "wheels_manifest.json").read_text(encoding="utf-8"))

WANT = {
    "openhands-sdk",
    "openhands-tools",
    "browser-use",
    "litellm",
    "pydantic",
    "openai",
    "httpx",
    "anyio",
    "mcp",
    "fastmcp",
    "fastmcp-slim",
    "rich",
    "tiktoken",
    "tenacity",
    "psutil",
    "pytest",
    "numpy",
    "matplotlib",
    "pillow",
    "func-timeout",
    "agent-client-protocol",
    "typing-extensions",
    "click",
    "huggingface-hub",
    "websockets",
    "aiohttp",
    "jinja2",
    "python-dotenv",
    "trafilatura",
    "pypdf",
}


def main() -> int:
    print("target:", json.dumps(MANIFEST["target"], ensure_ascii=False))
    print("roots:", json.dumps(MANIFEST["roots"], ensure_ascii=False))
    print("count:", MANIFEST["package_count"], "unresolved:", MANIFEST["unresolved"])
    for pkg in sorted(MANIFEST["packages"], key=lambda p: p["name"]):
        if pkg["name"] not in WANT:
            continue
        raw = (pkg.get("license") or "").strip().splitlines()
        licence = (raw[0] if raw else "")[:32]
        print(
            f"{pkg['name']:26s} {pkg['version']:14s} {licence:32s} "
            f"py{pkg.get('requires_python')} local_built={pkg.get('locally_built')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
