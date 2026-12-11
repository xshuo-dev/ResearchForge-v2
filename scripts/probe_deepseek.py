"""One minimal DeepSeek-official probe: resolve the key without printing it."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BASE = "https://api.deepseek.com"
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-flash")


def resolve_key() -> tuple[str, str]:
    value = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if value:
        return value, "process env"
    path = Path.home() / ".dsh" / ".credentials.yaml"
    if path.exists():
        import re

        text = path.read_text(encoding="utf-8", errors="replace")
        match = re.search(r"DEEPSEEK_API_KEY:\s*(\S+)", text)
        if match:
            return match.group(1).strip("\"'"), "dsh credentials ref"
    return "", "none"


def mask(value: str) -> dict:
    return {"length": len(value), "prefix": value[:3] + "..." if value else ""}


def call(key: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        BASE + path,
        data=data,
        method="POST" if data else "GET",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = response.read().decode("utf-8", "replace")
            return {"status": response.status, "elapsed_s": round(time.time() - started, 2), "body": payload[:800]}
    except urllib.error.HTTPError as error:
        return {"status": error.code, "elapsed_s": round(time.time() - started, 2),
                "body": error.read().decode("utf-8", "replace")[:800]}
    except Exception as error:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        return {"status": None, "elapsed_s": round(time.time() - started, 2), "error": f"{type(error).__name__}: {error}"}


def main() -> int:
    key, source = resolve_key()
    result: dict = {"base_url": BASE, "model": MODEL, "key": mask(key), "key_source": source}
    if not key:
        result["verdict"] = "no key is visible to this process"
        REPO.joinpath("evidence", "deepseek_probe.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 2
    result["models"] = call(key, "/models")
    if result["models"].get("status") == 200:
        result["chat"] = call(key, "/chat/completions", {
            "model": MODEL,
            "messages": [{"role": "user", "content": "Reply with the single word RESEARCHFORGE_P0_OK"}],
            "max_tokens": 16,
            "stream": False,
        })
        result["verdict"] = "chat attempted"
    else:
        result["verdict"] = "the credential is not accepted by api.deepseek.com"
    REPO.joinpath("evidence", "deepseek_probe.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    printable = dict(result)
    print(json.dumps(printable, indent=2, ensure_ascii=False)[:1600])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
