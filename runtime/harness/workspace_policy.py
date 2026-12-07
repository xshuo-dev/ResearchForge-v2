"""Per-agent workspace isolation and deliverable verification.

RC5 gave every agent the whole project directory. Parallel agents therefore
wrote the same names (``methodology.md`` twice in one run) and the scheduler
accepted whatever file happened to be newest. This module defines the layout
that makes that impossible:

``<project>/workspace/agents/<agent>/``   one writable private tree per agent
``<project>/workspace/shared/<node>/``    read-only upstream context
``<project>/workspace/deliverables/``     Research Director only
``<project>/<deliverable>>``              final delivery mirror, Director only

The scheduler snapshots the project before a node runs and compares afterwards;
any write outside the node's private tree is a policy violation, even if two
agents happened to choose different names. Naming tricks alone do not count as
isolation, so the check is on the real changed paths.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import time
from pathlib import Path
from typing import Iterable

WORKSPACE_DIR = "workspace"
AGENTS_DIR = "agents"
SHARED_DIR = "shared"
DELIVERABLES_DIR = "deliverables"

#: Files smaller than this (after stripping whitespace) are treated as empty.
MIN_DELIVERABLE_CHARS = 40

_PLACEHOLDER_PATTERNS = (
    re.compile(r"^\s*(todo|tbd|fixme|placeholder|xxx)\b", re.IGNORECASE),
    re.compile(r"^\s*<[^>]{0,80}>\s*$"),
    re.compile(r"^\s*\(?\.\.\.\)?\s*$"),
    re.compile(r"^\s*lorem ipsum", re.IGNORECASE),
    re.compile(r"^\s*(待补充|占位|略|空)\s*$"),
)

#: Runtime bookkeeping that is never an agent deliverable.
IGNORED_PARTS = {".rf", ".runtime", ".git", ".venv", "__pycache__", "node_modules"}


def slug(value: str) -> str:
    text = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value or "").strip()).strip("-._")
    return text[:64] or "agent"


def agent_root(project_root: Path, agent_id: str) -> Path:
    return Path(project_root) / WORKSPACE_DIR / AGENTS_DIR / slug(agent_id)


def shared_root(project_root: Path) -> Path:
    return Path(project_root) / WORKSPACE_DIR / SHARED_DIR


def deliverables_root(project_root: Path) -> Path:
    return Path(project_root) / WORKSPACE_DIR / DELIVERABLES_DIR


def rel_posix(path: Path, root: Path) -> str:
    return Path(os.path.relpath(str(path), str(root))).as_posix()


def safe_child(base: Path, rel: str) -> Path:
    """Resolve ``rel`` inside ``base``; refuse absolute paths and traversal."""
    text = str(rel or "").replace("\\", "/").strip()
    if not text:
        raise ValueError("path must not be empty")
    candidate = Path(text)
    if candidate.is_absolute() or re.match(r"^[A-Za-z]:", text):
        raise ValueError(f"absolute paths are refused: {rel}")
    parts = [part for part in text.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise ValueError(f"parent traversal is refused: {rel}")
    resolved = (Path(base) / Path(*parts)).resolve()
    real_base = Path(base).resolve()
    if resolved != real_base and real_base not in resolved.parents:
        raise ValueError(f"path escapes its base: {rel}")
    return resolved


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def looks_like_placeholder(text: str) -> bool:
    body = str(text or "").strip()
    if not body:
        return True
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    if not lines:
        return True
    if len(lines) <= 2 and all(any(p.match(line) for p in _PLACEHOLDER_PATTERNS) for line in lines):
        return True
    return all(any(p.match(line) for p in _PLACEHOLDER_PATTERNS) for line in lines)


def verify_deliverable(path: Path) -> dict[str, object]:
    """Validate one deliverable file and return its real size/hash.

    Empty files and files that contain only placeholders (``TODO``, ``<...>``,
    ``...``, ``待补充``) are rejected. A rejected file is never registered as a
    node output, so it cannot mask a missing deliverable.
    """
    result: dict[str, object] = {"path": str(path), "ok": False, "reason": ""}
    try:
        stat = path.stat()
    except OSError as error:
        result["reason"] = f"stat failed: {type(error).__name__}: {error}"
        return result
    if not path.is_file():
        result["reason"] = "not a regular file"
        return result
    if stat.st_size == 0:
        result["reason"] = "file is empty"
        result["bytes"] = 0
        return result
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        result["reason"] = f"read failed: {type(error).__name__}: {error}"
        result["bytes"] = stat.st_size
        return result
    meaningful = re.sub(r"\s+", "", text)
    result["bytes"] = stat.st_size
    result["chars"] = len(meaningful)
    if len(meaningful) < MIN_DELIVERABLE_CHARS:
        result["reason"] = f"only {len(meaningful)} meaningful characters (minimum {MIN_DELIVERABLE_CHARS})"
        return result
    if looks_like_placeholder(text):
        result["reason"] = "content is only placeholder text"
        return result
    result["ok"] = True
    result["sha256"] = sha256_file(path)
    return result


def snapshot(root: Path, *, excludes: Iterable[str] = IGNORED_PARTS) -> dict[str, tuple[int, int]]:
    """``rel -> (size, mtime_ns)`` for every real file under ``root``.

    The fingerprint is size + mtime_ns. A delete-then-recreate that lands on
    the exact same size and the exact same mtime_ns tick would read as
    unchanged; that combination is vanishingly rare (sub-ns writes do not
    exist on this platform) and is accepted as a known limitation rather
    than adding a content-hash pass over every file on every snapshot.
    """
    excluded = set(excludes)
    found: dict[str, tuple[int, int]] = {}
    base = Path(root)
    if not base.exists():
        return found
    for current, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d not in excluded]
        for name in files:
            path = Path(current) / name
            rel = rel_posix(path, base)
            if any(part in excluded for part in Path(rel).parts):
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            found[rel] = (stat.st_size, stat.st_mtime_ns)
    return found


def changed_paths(
    before: dict[str, tuple[int, int]], after: dict[str, tuple[int, int]]
) -> list[str]:
    changed = set(after)
    changed.update(before)
    return sorted(
        rel
        for rel in changed
        if before.get(rel) != after.get(rel)
    )


def is_under(rel: str, prefix: str) -> bool:
    rel = str(rel or "").replace("\\", "/")
    prefix = str(prefix or "").replace("\\", "/").strip("/")
    return rel == prefix or rel.startswith(prefix + "/")


def write_atomic(target: Path, data: bytes) -> None:
    """Write bytes with a temp file + replace so readers never see half a file."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + f".tmp-{os.getpid()}-{int(time.time() * 1000)}")
    try:
        with temp.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
    finally:
        if temp.exists():
            try:
                temp.unlink()
            except OSError:
                pass


def publish_file(source: Path, target: Path) -> dict[str, object]:
    """Copy one verified artifact to a controlled destination and hash it."""
    data = Path(source).read_bytes()
    write_atomic(target, data)
    return {
        "path": str(target),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def copy_tree(source: Path, target: Path) -> None:
    if Path(target).exists():
        return
    shutil.copytree(source, target)
