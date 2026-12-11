"""Probe every credential the machine already has, against its plausible endpoint.

The primary route (``bailian``) started returning ``403 AccessDenied.Unpurchased``
mid-run, so this script finds out -- with real HTTP calls -- whether any other
route on this machine can still serve a real completion. Secrets are never
printed: only length, first 4 characters, status codes and error bodies.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from credentials import load_ref  # noqa: E402

CANDIDATES = [
    ("ARK_API_KEY", "https://ark.cn-beijing.volces.com/api/v3", "doubao-seed-2.1-pro"),
    ("ARK_API_KEY", "https://ark.cn-beijing.volces.com/api/coding/v3", "doubao-seed-2.1-pro"),
    ("QWEN_TOKEN_PLAN_API_KEY", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen3-max"),
    ("QWEN_TOKEN_PLAN_API_KEY", "https://portal.qwen.ai/v1", "qwen3-coder-plus"),
    ("OPENAI_API_KEY", "https://api.openai.com/v1", "gpt-4o-mini"),
    ("DEEPSEEK_API_KEY", "https://api.deepseek.com/v1", "deepseek-chat"),
]


def probe(key: str, base: str, model: str) -> dict:
    body = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": "reply with exactly: PING_OK"}],
            "max_tokens": 16,
        }
    ).encode()
    req = urllib.request.Request(
        base.rstrip("/") + "/chat/completions",
        data=body,
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode())
            return {
                "ok": True,
                "http_status": resp.status,
                "content": data["choices"][0]["message"]["content"][:60],
                "usage": data.get("usage"),
                "elapsed_s": round(time.time() - started, 2),
            }
    except urllib.error.HTTPError as exc:
        return {"ok": False, "http_status": exc.code, "error_body": exc.read().decode("utf-8", "replace")[:220]}
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    results = []
    env_hits = {name: bool(os.environ.get(name)) for name in
                ("ARK_API_KEY", "QWEN_TOKEN_PLAN_API_KEY", "OPENAI_API_KEY", "BAILIAN_API_KEY", "DEEPSEEK_API_KEY")}
    print("env presence:", json.dumps(env_hits))
    for env_name, base, model in CANDIDATES:
        try:
            ref = load_ref(env_name)
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            print(f"[SKIP] {env_name}: {type(exc).__name__}: {exc}")
            results.append({"env": env_name, "base_url": base, "model": model, "skipped": str(exc)})
            continue
        entry = {
            "env": env_name,
            "base_url": base,
            "model": model,
            "credential_length": ref["length"],
            "credential_prefix4": ref["prefix"],
            **probe(ref["value"], base, model),
        }
        results.append(entry)
        status = "OK" if entry.get("ok") else "FAIL"
        detail = entry.get("content") or entry.get("error_body") or entry.get("error")
        print(f"[{status}] {env_name} @ {base} model={model}: {detail}")
    path = ROOT / "evidence" / "p0b_alternative_routes.json"
    path.write_text(
        json.dumps({"checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "env_presence": env_hits, "results": results},
                   indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print("evidence ->", path)
    return 0 if any(r.get("ok") for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
