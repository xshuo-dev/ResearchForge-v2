"""Suppression ratchet.

The codebase carries a large, deliberate set of lint suppressions: most of them are
`# noqa: BLE001` on the sidecar boundary, where a resident process must not die
because one handler raised. That policy is defensible, but the absolute count had
been drifting upward unnoticed (153 -> 358 in one release cycle).

This gate does not demand the suppressions be removed. It demands the number never
grow again without somebody deciding to raise the baseline in the same commit.

Usage:
    python scripts/check_suppressions.py            # check against baseline
    python scripts/check_suppressions.py --update   # rewrite the baseline
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

BASELINE = Path("scripts/suppression_baseline.json")

METRICS = {
    "noqa": ["git", "grep", "-h", "# noqa", "--", "*.py"],
    "type_ignore": ["git", "grep", "-h", "type: ignore", "--", "*.py"],
    "except_exception": ["git", "grep", "-h", "except Exception", "--", "*.py"],
    "eslint_disable": ["git", "grep", "-h", "eslint-disable", "--", "*.ts", "*.tsx"],
    "ts_ignore": ["git", "grep", "-h", "@ts-ignore", "--", "*.ts", "*.tsx"],
}


def measure() -> dict[str, int]:
    counts: dict[str, int] = {}
    for name, command in METRICS.items():
        result = subprocess.run(command, capture_output=True, text=True)
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        counts[name] = len(lines)
    return counts


def main() -> int:
    counts = measure()

    if "--update" in sys.argv:
        BASELINE.write_text(json.dumps(counts, indent=2) + "\n", encoding="utf-8")
        print("baseline updated:", counts)
        return 0

    if not BASELINE.exists():
        print("no baseline; run with --update once and commit the result")
        return 1

    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    grew = {name: (baseline.get(name, 0), value) for name, value in counts.items() if value > baseline.get(name, 0)}

    for name, value in counts.items():
        was = baseline.get(name, 0)
        sign = "+" if value > was else ("" if value == was else "-")
        print(f"{name:18} {was:4} -> {value:4}  {sign}{abs(value - was)}")

    if grew:
        print("\nSuppressions grew. Replace the new ones with a narrower check, or raise")
        print("the baseline deliberately with `--update` in the same commit.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
