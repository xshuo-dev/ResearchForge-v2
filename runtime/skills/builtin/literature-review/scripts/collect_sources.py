"""Write a source index for a folder of papers.

This script is deliberately boring: it walks a directory, classifies what it finds, and
writes one CSV. It does not fetch anything, does not extract text and never modifies a
source. Anything that needs a network or a model belongs to the agent, not here - which
is also why a reviewer can approve running it without granting broader access.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

READABLE = {".pdf", ".md", ".txt", ".docx"}
MAX_FILES = 500


def classify(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in READABLE:
        return suffix.lstrip(".")
    return "other"


def collect(root: Path, limit: int = MAX_FILES) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for directory, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(name for name in dirnames if not name.startswith("."))
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            path = Path(directory) / name
            try:
                stat = path.stat()
            except OSError as error:
                rows.append(
                    {
                        "file": path.relative_to(root).as_posix(),
                        "kind": "unreadable",
                        "bytes": "0",
                        "modified": "",
                        "note": f"{type(error).__name__}",
                    }
                )
                continue
            rows.append(
                {
                    "file": path.relative_to(root).as_posix(),
                    "kind": classify(path),
                    "bytes": str(stat.st_size),
                    "modified": __import__("time").strftime("%Y-%m-%d", __import__("time").localtime(stat.st_mtime)),
                    "note": "",
                }
            )
            if len(rows) >= limit:
                return rows
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Index the papers in a folder.")
    parser.add_argument("--root", default=".", help="directory to scan")
    parser.add_argument("--out", default="sources.csv", help="CSV file to write")
    parser.add_argument("--limit", type=int, default=MAX_FILES)
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2

    rows = collect(root, max(1, min(args.limit, MAX_FILES)))
    out = Path(args.out)
    if not out.is_absolute():
        out = root / out
    with open(out, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["file", "kind", "bytes", "modified", "note"])
        writer.writeheader()
        writer.writerows(rows)

    readable = sum(1 for row in rows if row["kind"] in {"pdf", "md", "txt", "docx"})
    print(f"indexed {len(rows)} file(s), {readable} readable source(s) -> {out.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
