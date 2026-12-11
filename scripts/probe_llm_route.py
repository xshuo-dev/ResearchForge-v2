#!/usr/bin/env python3
"""P0-B probe: can this machine make a *real* model API call?

Uses only urllib (no anonymous pipes needed, so it works even under the Low
integrity sandbox) against OpenAI-compatible endpoints.

Credential handling
-------------------
The API key is read at runtime from the DSH credential store
(`%USERPROFILE%\\.dsh\\.credentials.yaml`, `refs:` section) or from an
environment variable of the same name. It is never printed, never written to
disk, and never included in the JSON evidence file -- only its length and a
4-character prefix shape are recorded so the result can be audited without
leaking the secret.

Usage:
    python scripts/probe_llm_route.py [--route bailian|ark-coding] [--model ID]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence" / "p0b_llm_probe.json"
CRED_PATH = Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".dsh" / ".credentials.yaml"

ROUTES = {
    # AliCloud Bailian private workspace, OpenAI-compatible surface.
    "bailian": {
        "base_url": "https://ws-hyq21bnl4plehena.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
        "key_env": "BAILIAN_API_KEY",
        "default_model": "deepseek-v4-flash-0731",
    },
    # Volcengine Ark coding-plan surface (this is what DSH itself is routed to).
    "ark-coding": {
        "base_url": "https://ark.cn-beijing.volces.com/api/coding/v3",
        "key_env": "DEEPSEEK_API_KEY",
        "default_model": "deepseek-v4-flash",
    },
}


def load_ref(name: str) -> str | None:
    """Resolve one credential by env var first, then DSH credential store."""
    value = os.environ.get(name)
    if value:
        return value

    if not CRED_PATH.exists():
        return None

    text = CRED_PATH.read_text(encoding="utf-8", errors="replace")
    in_refs = False
    for raw in text.splitlines():
        if re.match(r"^refs:\s*$", raw):
            in_refs = True
            continue
        if in_refs:
            if raw and not raw.startswith((" ", "\t")):
                break  # left the refs block
            m = re.match(r"^\s+([A-Za-z0-9_]+):\s*(.+?)\s*$", raw)
            if m and m.group(1) == name:
                return m.group(2).strip().strip("'\"")
    return None


def shape_of(secret: str) -> dict:
    """Non-reversible fingerprint so evidence stays auditable but safe."""
    return {
        "length": len(secret),
        "prefix4": secret[:4],
        "looks_like_ark": secret.startswith("ark-"),
        "looks_like_sk": secret.startswith("sk-"),
    }


def chat(base_url: str, key: str, model: str, prompt: str, timeout: int = 120) -> dict:
    url = base_url.rstrip("/") + "/chat/completions"
    body = json.dumps(
        {
            "model": model,
            "messages": [
                {"role": "system", "content": "You are a terse test probe. Reply with exactly the token asked for."},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": 32,
            "temperature": 0,
        }
    ).encode()

    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        elapsed = round(time.time() - started, 2)
        choice = (payload.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        return {
            "ok": True,
            "http_status": 200,
            "elapsed_s": elapsed,
            "model_requested": model,
            "model_returned": payload.get("model"),
            "content": message.get("content"),
            "finish_reason": choice.get("finish_reason"),
            "usage": payload.get("usage"),
            "response_id": payload.get("id"),
        }
    except urllib.error.HTTPError as exc:
        elapsed = round(time.time() - started, 2)
        detail = exc.read().decode("utf-8", errors="replace")[:1500]
        return {"ok": False, "http_status": exc.code, "elapsed_s": elapsed, "error_body": detail}
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--route", default="bailian", choices=sorted(ROUTES))
    ap.add_argument("--model", default=None)
    ap.add_argument("--all", action="store_true", help="probe every configured route")
    args = ap.parse_args()

    plan = list(ROUTES.items()) if args.all else [(args.route, ROUTES[args.route])]

    results = []
    for name, cfg in plan:
        key = load_ref(cfg["key_env"])
        entry: dict = {
            "route": name,
            "base_url": cfg["base_url"],
            "key_env": cfg["key_env"],
            "model": args.model or cfg["default_model"],
        }
        if not key:
            entry["result"] = {"ok": False, "error": f"credential {cfg['key_env']} not found"}
        else:
            entry["credential"] = shape_of(key)
            entry["result"] = chat(
                cfg["base_url"],
                key,
                entry["model"],
                "Reply with exactly: RESEARCHFORGE_P0_OK",
            )
        results.append(entry)
        state = "OK" if entry["result"].get("ok") else "FAIL"
        print(f"[{state}] route={name} model={entry['model']} "
              f"status={entry['result'].get('http_status')} "
              f"usage={entry['result'].get('usage')}")

    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(
        json.dumps({"probe": "P0-B real model API probe", "results": results}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"evidence -> {EVIDENCE}")
    return 0 if all(r["result"].get("ok") for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
