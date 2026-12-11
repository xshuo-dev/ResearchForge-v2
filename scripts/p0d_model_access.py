"""P0D-01: one minimal call per configured model route, no retries, sanitized evidence."""
import json, os, sys, time, urllib.error, urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
from credentials import CONFIG, load_ref  # noqa: E402

OUT = REPO / "evidence" / "p0d_model_access.json"


def call(url, payload, key, timeout=45):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    req.add_header("Authorization", f"Bearer {key}")
    req.add_header("Content-Type", "application/json")
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(4000).decode("utf-8", "replace")
            return {"status": resp.status, "elapsed_s": round(time.time() - started, 2),
                    "body": body[:1200]}
    except urllib.error.HTTPError as exc:
        body = exc.read(1200).decode("utf-8", "replace")
        return {"status": exc.code, "elapsed_s": round(time.time() - started, 2),
                "body": body, "headers": {k: v for k, v in exc.headers.items()
                                          if k.lower() in ("x-request-id", "www-authenticate",
                                                           "content-type", "server", "date")}}
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        return {"status": None, "error": f"{type(exc).__name__}: {exc}"}


report = {"checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "routes": {}, "conclusion": {}}

bailian = load_ref(CONFIG["bailian_key_env"])["value"]
base = CONFIG["bailian_base_url"].rstrip("/")
model = CONFIG["bailian_model"]

# Route A: bailian chat (the exact call the runtime makes) -- exactly once.
report["routes"]["bailian_chat"] = {
    "endpoint": f"{base}/chat/completions",
    "model": model,
    **call(f"{base}/chat/completions",
           {"model": model, "messages": [{"role": "user", "content": "ping"}], "max_tokens": 1},
           bailian),
}
# Route B: bailian model listing (authorization check, no inference, once).
report["routes"]["bailian_models"] = {"endpoint": f"{base}/models", **call(f"{base}/models", None, bailian)}

chat = report["routes"]["bailian_chat"]
models = report["routes"]["bailian_models"]
body = chat.get("body", "")
report["conclusion"] = {
    "key_authenticates": models.get("status") == 200,
    "models_visible": models.get("body", "").count('"id"'),
    "chat_status": chat.get("status"),
    "error_code": "AccessDenied.Unpurchased" if "AccessDenied.Unpurchased" in body else None,
    "classification": None,
}
if report["conclusion"]["key_authenticates"] and chat.get("status") == 403:
    report["conclusion"]["classification"] = (
        "entitlement: the API key authenticates (model list works) but the account has not "
        "purchased/activated this model, so inference is refused"
    )
OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
print(json.dumps(report, indent=2, ensure_ascii=False)[:2600])
