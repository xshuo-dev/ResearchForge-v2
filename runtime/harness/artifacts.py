"""Artifact integrity: recompute what the index claims."""

from __future__ import annotations
import logging
import sys

import hashlib
import os
from pathlib import Path
from typing import Any



_log = logging.getLogger(__name__)
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_artifacts(store: Any, project_id: str, run_id: str | None = None) -> dict[str, Any]:
    """Rehash every indexed artifact and report drift.

    A mismatch means the file changed after the run wrote it: the UI must show
    the artifact as stale rather than silently rendering different bytes.
    """
    rows = store.list_artifacts(project_id, run_id) if run_id else store.list_artifacts(project_id)
    checked = 0
    missing: list[str] = []
    mismatched: list[dict[str, Any]] = []
    try:
        root = Path(os.path.realpath(store.get_project(project_id)["root"]))
    except Exception:  # unknown project  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
        _log.debug("suppressed exception at %s:%d: %s", __name__, 31, sys.exc_info()[1])
        return {"projectId": project_id, "runId": run_id, "checked": 0, "missing": [],
                "mismatched": [], "ok": False, "error": "unknown project"}
    # Only the newest row per rel_path is authoritative: an earlier hash is a
    # historical version, not drift.
    newest: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = str(row["rel_path"])
        current = newest.get(key)
        if current is None or str(row["created_at"]) >= str(current["created_at"]):
            newest[key] = row
    for row in newest.values():
        path = Path(os.path.realpath(root / str(row["rel_path"])))
        checked += 1
        if path != root and root not in path.parents:
            mismatched.append({"artifactId": row["artifact_id"], "path": str(path),
                               "expected": row["sha256"], "actual": "outside the project"})
            continue
        if not path.exists():
            missing.append(str(path))
            continue
        actual = sha256_file(path)
        if actual != row["sha256"]:
            mismatched.append(
                {
                    "artifactId": row["artifact_id"],
                    "path": str(path),
                    "expected": row["sha256"],
                    "actual": actual,
                }
            )
    return {
        "projectId": project_id,
        "runId": run_id,
        "checked": checked,
        "missing": missing,
        "mismatched": mismatched,
        "ok": not missing and not mismatched,
    }
