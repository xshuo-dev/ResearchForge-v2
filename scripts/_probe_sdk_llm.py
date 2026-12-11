"""Probe: can OpenHands' LLM wrapper drive the Bailian OpenAI-compatible endpoint?

Writes evidence/p0b_llm_via_sdk.json. The API key is read from the DSH credential
store at runtime and never written to disk.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("OPENHANDS_SUPPRESS_BANNER", "1")

sys.path.insert(0, str(Path(__file__).resolve().parent))

from credentials import load_ref, CONFIG  # noqa: E402

from openhands.sdk import LLM  # noqa: E402
from openhands.sdk.llm.message import Message, TextContent  # noqa: E402


def main() -> int:
    ref = load_ref("BAILIAN_API_KEY")
    base_url = CONFIG["bailian_base_url"]
    model = CONFIG["bailian_model"]

    results = []
    for model_id in (f"openai/{model}", model):
        started = time.time()
        entry: dict = {"model_id": model_id, "base_url": base_url}
        try:
            llm = LLM(
                model=model_id,
                base_url=base_url,
                api_key=ref["value"],
                usage_id="p0b_llm_probe",
                num_retries=0,
                timeout=60,
            )
            response = llm.completion(
                messages=[
                    Message(
                        role="user",
                        content=[
                            TextContent(
                                text="Reply with exactly: RESEARCHFORGE_SDK_LLM_OK"
                            )
                        ],
                    )
                ]
            )
            elapsed = round(time.time() - started, 2)
            content = "".join(
                getattr(part, "text", "") or "" for part in response.message.content
            )
            entry.update(
                {
                    "ok": bool(content),
                    "elapsed_s": elapsed,
                    "content": content,
                    "tool_calls": len(response.message.tool_calls or []),
                    "raw_response_id": getattr(
                        response.raw_response, "id", None
                    ),
                    "usage": (
                        response.raw_response.usage.model_dump()
                        if getattr(response.raw_response, "usage", None) is not None
                        else None
                    ),
                    "metrics": {
                        "accumulated_cost": llm.metrics.accumulated_cost,
                        "token_usage": (
                            llm.metrics.accumulated_token_usage.model_dump()
                            if llm.metrics.accumulated_token_usage
                            else None
                        ),
                    },
                }
            )
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            entry.update(
                {
                    "ok": False,
                    "elapsed_s": round(time.time() - started, 2),
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
        results.append(entry)
        print(json.dumps(entry, indent=2, ensure_ascii=False)[:1500])

    out = Path("evidence/p0b_llm_via_sdk.json")
    out.write_text(
        json.dumps(
            {
                "sdk_version": __import__("openhands.sdk", fromlist=["__version__"]).__version__,
                "base_url": base_url,
                "model": model,
                "key_fingerprint": {
                    "len": ref["length"],
                    "prefix": ref["prefix"],
                    "source": ref["source"],
                },
                "attempts": results,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"\nwrote {out}")
    return 0 if any(r.get("ok") for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
