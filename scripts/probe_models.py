"""Check which models still answer on the configured OpenAI-compatible endpoint.

Written after the primary route started returning 403 AccessDenied.Unpurchased.
"""

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from credentials import CONFIG, load_ref  # noqa: E402

MODELS = [
    "deepseek-v4-flash-0731",
    "deepseek-v4.1-flash",
    "deepseek-v4-pro",
    "qwen3.8-max-0902",
    "glm-5.3",
]


def main() -> int:
    key = load_ref(CONFIG["bailian_key_env"])["value"]
    url = CONFIG["bailian_base_url"].rstrip("/") + "/chat/completions"
    out = {"base_url": CONFIG["bailian_base_url"], "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "models": []}
    for model in MODELS:
        body = json.dumps(
            {
                "model": model,
                "messages": [{"role": "user", "content": "reply with exactly: PING_OK"}],
                "max_tokens": 16,
            }
        ).encode()
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        )
        started = time.time()
        entry = {"model": model}
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode())
                entry.update(
                    ok=True,
                    http_status=resp.status,
                    content=data["choices"][0]["message"]["content"][:40],
                    usage=data.get("usage"),
                    elapsed_s=round(time.time() - started, 2),
                )
                print(f"[OK]   {model}: {entry['content']!r} {entry['elapsed_s']}s")
        except urllib.error.HTTPError as exc:
            payload = exc.read().decode("utf-8", "replace")
            entry.update(ok=False, http_status=exc.code, error_body=payload[:300])
            print(f"[FAIL] {model}: {exc.code} {payload[:120]}")
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            entry.update(ok=False, error=f"{type(exc).__name__}: {exc}")
            print(f"[ERR]  {model}: {type(exc).__name__}: {exc}")
        out["models"].append(entry)

    path = ROOT / "evidence" / "p0b_model_availability.json"
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print("evidence ->", path)
    return 0 if any(m.get("ok") for m in out["models"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
