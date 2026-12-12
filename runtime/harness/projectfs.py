"""Project-scoped file access for the local harness.

This is a *path policy*, not an operating-system sandbox. It guarantees that a
request handled by the sidecar can only touch files inside the project it names.
It does not, and cannot, stop a Python process that a task started from reading
anything the current user can read - see docs/security/P0C_SECURITY.md.
"""

from __future__ import annotations
import logging
import sys

import os
import re
from pathlib import Path
from typing import Any

PROJECT_ID_RE = re.compile(r"^prj_[A-Za-z0-9]{4,32}$")
MAX_NAME = 240

#: Windows device names are not files: opening them talks to a device driver.
RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)



_log = logging.getLogger(__name__)
def _is_reserved(part: str) -> bool:
    stem = part.split(".")[0].upper()
    return stem in RESERVED_NAMES or part.upper() in RESERVED_NAMES


class ProjectPathError(Exception):
    """Raised when a path is outside the project it claims to belong to."""


def _strip(name: str) -> str:
    text = str(name).strip().replace("/", os.sep).replace("\\", os.sep)
    return text


def safe_rel(rel: str) -> str:
    """Validate a project-relative path; refuse anything that can escape."""
    text = _strip(rel)
    if not text or text in (".", os.sep):
        return ""
    if "\x00" in text:
        raise ProjectPathError("path contains a NUL byte")
    if text.startswith("\\\\"):
        raise ProjectPathError("UNC paths are refused")
    if os.path.isabs(text) or text.startswith("\\") or text.startswith("/"):
        raise ProjectPathError("absolute paths are refused")
    if re.match(r"^[A-Za-z]:", text):
        raise ProjectPathError("drive-qualified paths are refused")
    parts = [part for part in text.split(os.sep) if part not in ("", ".")]
    for part in parts:
        if part == "..":
            raise ProjectPathError("parent traversal is refused")
        if len(part) > MAX_NAME:
            raise ProjectPathError("path segment is too long")
        if ":" in part:
            # `notes.txt:payload` is not a child file, it is an alternate data stream
            # attached to an existing file, and Windows will happily write it.
            raise ProjectPathError("alternate data streams are refused")
        if _is_reserved(part):
            raise ProjectPathError("reserved device names are refused")
    if any(part.startswith("$") for part in parts):
        raise ProjectPathError("administrative shares and device names are refused")
    return os.sep.join(parts)


def project_root(store: Any, project_id: str) -> Path:
    if not PROJECT_ID_RE.match(str(project_id)):
        raise ProjectPathError("invalid project id")
    try:
        project = store.get_project(project_id)
    except Exception as error:  # StoreError or KeyError: no such project  # noqa: BLE001 - long-running loop: telemetry or one node must not stop the run
        _log.debug("suppressed exception at %s:%d: %s", __name__, 76, sys.exc_info()[1])
        raise ProjectPathError(f"unknown project: {project_id}") from error
    root = Path(str(project["root"]))
    if not root.exists():
        raise ProjectPathError("project directory is missing")
    return root


def resolve_project_path(store: Any, project_id: str, rel: str, *, must_exist: bool = False) -> Path:
    """Resolve *rel* inside the named project, following symlinks safely.

    Both the project root and the candidate are resolved through the real file
    system, so a junction, symlink or reparse point that points elsewhere is
    rejected even though the textual path looks contained.
    """
    root = project_root(store, project_id)
    cleaned = safe_rel(rel)
    candidate = (root / cleaned) if cleaned else root
    real_root = Path(os.path.realpath(root))
    real = Path(os.path.realpath(candidate))
    if real != real_root and real_root not in real.parents:
        raise ProjectPathError("path escapes the project root")
    if must_exist and not real.exists():
        raise ProjectPathError("path does not exist")
    return real


def list_project_files(store: Any, project_id: str, *, limit: int = 400) -> list[dict[str, Any]]:
    root = Path(os.path.realpath(project_root(store, project_id)))
    entries: list[dict[str, Any]] = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in sorted(dirs) if d not in {".git", "__pycache__", ".rf"}]
        for name in sorted(files):
            full = Path(base) / name
            try:
                real = Path(os.path.realpath(full))
                if real_root_check(root, real) is False:
                    continue
                stat = full.stat()
            except (OSError, ValueError):
                continue
            entries.append(
                {
                    "rel": str(real.relative_to(root)).replace(os.sep, "/"),
                    "bytes": stat.st_size,
                    "modifiedMs": int(stat.st_mtime * 1000),
                }
            )
            if len(entries) >= limit:
                return entries
    return entries


def real_root_check(root: Path, real: Path) -> bool:
    return real == root or root in real.parents
