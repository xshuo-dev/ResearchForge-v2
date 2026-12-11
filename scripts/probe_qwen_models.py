"""Find a model that actually answers on the DashScope compatible endpoint.

The primary bailian route is exhausted (403 AccessDenied.Unpurchased), but the
QWEN token-plan key lists 182 models. This pins down which ones really complete.
"""

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from credentials import load_ref  # noqa: E402

BASE = "https://dashscope.aliyuncs.com/compatible-mode/v1"
MODELS = ["qwen3.8-max", "qwen-max", "qwen-plus", "qwen3.8-flash", "qwen3.7-max", "qwen3.8-27b"]


def main() -> int:
    key = load_ref("QWEN_TOKEN_PLAN_API_KEY")["value"]
    results = []
    for model in MODELS:
        body = json.dumps(
            {
                "model": model,
                "messages": [{"role": "user", "content": "reply with exactly: PING_OK"}],
                "max_tokens": 24,
            }
        ).encode()
        req = urllib.request.Request(
            BASE + "/chat/completions",
            data=body,
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        )
        started = time.time()
        entry = {"model": model, "base_url": BASE}
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.loads(resp.read().decode())
                entry.update(
                    ok=True,
                    http_status=resp.status,
                    content=data["choices"][0]["message"]["content"][:60],
                    usage=data.get("usage"),
                    elapsed_s=round(time.time() - started, 2),
                )
                print(f"[OK]   {model}: {entry['content']!r} {entry['elapsed_s']}s {entry['usage']}")
        except urllib.error.HTTPError as exc:
            entry.update(ok=False, http_status=exc.code, error_body=exc.read().decode("utf-8", "replace")[:220])
            print(f"[FAIL] {model}: {exc.code} {entry['error_body'][:120]}")
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            entry.update(ok=False, error=f"{type(exc).__name__}: {exc}")
            print(f"[ERR]  {model}: {type(exc).__name__}: {exc}")
        results.append(entry)

    path = ROOT / "evidence" / "p0b_qwen_probe.json"
    path.write_text(
        json.dumps({"checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "results": results}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print("evidence ->", path)
    return 0 if any(r.get("ok") for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
