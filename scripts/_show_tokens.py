"""Per-run token breakdown from the recorded execution logs (documentation aid)."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOTALS = ("prompt_tokens", "completion_tokens", "reasoning_tokens", "cache_read_tokens", "total_tokens")


def main() -> int:
    grand = dict.fromkeys(TOTALS, 0)
    calls = 0
    for log in sorted((ROOT / "workspaces").glob("p0b-*/execution.log")):
        sums = dict.fromkeys(TOTALS, 0)
        n = 0
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec["type"] != "token.usage":
                continue
            payload = rec["payload"]
            n += 1
            for key in TOTALS:
                value = payload.get(key) or 0
                if isinstance(value, int):
                    sums[key] += value
        if n:
            print(f"{log.parent.name:24s} calls={n:2d} " + " ".join(f"{k.split('_')[0]}={sums[k]}" for k in TOTALS))
        calls += n
        for key in TOTALS:
            grand[key] += sums[key]
    print("-" * 88)
    print(f"{'GRAND TOTAL':24s} calls={calls:2d} " + " ".join(f"{k.split('_')[0]}={grand[k]}" for k in TOTALS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
