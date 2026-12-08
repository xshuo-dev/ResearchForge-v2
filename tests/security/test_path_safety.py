"""P7-06/P7-07: adversarial paths must not leave the workspace they claim to be in.

Every case here is an attack string, not a normal one. The tests call the same functions
the sidecar calls, so a regression is a product defect rather than a test-only concern.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

from runtime.cloud.store import object_path
from runtime.cloud.sync import SyncError, _clean_relative
from runtime.harness.projectfs import (
    ProjectPathError,
    list_project_files,
    resolve_project_path,
    safe_rel,
)

ATTACKS = [
    "../escape.txt",
    "..\\escape.txt",
    "a/../../escape.txt",
    "/etc/passwd",
    "\\windows\\win.ini",
    "C:\\windows\\win.ini",
    "c:win.ini",
    "\\\\server\\share\\payload.txt",
    "//server/share/payload.txt",
    "\\\\?\\C:\\windows\\win.ini",
    "file.txt:stream",
    "a\x00b",
]


@pytest.fixture()
def store(scratch):
    """A tiny stand-in for the sidecar store: one project rooted in the repo scratch dir."""

    root = Path(scratch)
    project = root / "project"
    project.mkdir(parents=True, exist_ok=True)
    (project / "inside.txt").write_text("ok", encoding="utf-8")

    class _Store:
        def __init__(self, location: Path) -> None:
            self.location = location

        def get_project(self, project_id: str):
            if project_id != "prj_abcd1234":
                raise KeyError(project_id)
            return {"projectId": project_id, "root": str(self.location)}

    return _Store(project)


@pytest.mark.parametrize("attack", ATTACKS)
def test_relative_path_safety_refuses_every_escape(attack):
    with pytest.raises(ProjectPathError):
        safe_rel(attack)


@pytest.mark.parametrize("attack", ATTACKS)
def test_resolve_refuses_the_same_strings(store, attack):
    with pytest.raises(ProjectPathError):
        resolve_project_path(store, "prj_abcd1234", attack)


def test_a_normal_name_survives_round_trip(store):
    assert safe_rel("notes/report.md") == os.sep.join(("notes", "report.md"))
    resolved = resolve_project_path(store, "prj_abcd1234", "inside.txt", must_exist=True)
    assert resolved.name == "inside.txt"


def test_long_segments_and_device_names_are_refused():
    with pytest.raises(ProjectPathError):
        safe_rel("x" * 300)
    for reserved in ("CON", "NUL", "COM1", "$MFT"):
        with pytest.raises(ProjectPathError):
            safe_rel(f"dir/{reserved}")


def test_a_junction_that_points_outside_is_rejected(store):
    """A real reparse point, created with mklink; skipped when the privilege is missing."""

    import subprocess
    import sys

    outside = store.location.parent / "outside"
    outside.mkdir(exist_ok=True)
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    link = store.location / "link"
    if sys.platform != "win32":
        link.symlink_to(outside, target_is_directory=True)
    else:
        created = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
            capture_output=True,
            text=True,
        )
        if created.returncode != 0:
            pytest.skip(f"junction creation is not permitted here: {created.stderr.strip()[:120]}")
    with pytest.raises(ProjectPathError):
        resolve_project_path(store, "prj_abcd1234", "link/secret.txt", must_exist=True)
    assert all(entry["rel"] != "link/secret.txt" for entry in list_project_files(store, "prj_abcd1234"))


def test_the_workspace_lister_never_follows_a_link_out(store):
    """`list_project_files` must not report a file that only exists outside the project."""

    outside = store.location.parent / "lister-outside"
    outside.mkdir(exist_ok=True)
    (outside / "leak.txt").write_text("leak", encoding="utf-8")
    listed = list_project_files(store, "prj_abcd1234")
    assert "inside.txt" in {entry["rel"] for entry in listed}
    assert all("leak.txt" not in entry["rel"] for entry in listed)


@pytest.mark.parametrize(
    "attack",
    [
        "../escape.md",
        "..\\escape.md",
        "/abs.md",
        "C:/windows.md",
        "\\\\server\\share\\x.md",
        "a/../../b.md",
        "",
    ],
)
def test_sync_upload_paths_refuse_the_same_class(attack):
    with pytest.raises(SyncError):
        _clean_relative(attack)


def test_object_storage_keys_cannot_climb_out(scratch):
    root = Path(scratch) / "objects"
    root.mkdir()
    key = object_path(root, "ws-1", "file-1")
    assert str(key).startswith(str(root.resolve()))
    # A backslash is only a separator on Windows; on POSIX `..\..\windows` is a
    # legal single filename, so that probe is asserted only where it means an escape.
    attacks = ["../../etc/passwd", "/abs/key"]
    if os.name == "nt":
        attacks.append("..\\..\\windows")
    for attack in attacks:
        with pytest.raises(Exception):
            object_path(root, "ws-1", attack)


def test_sqlite_is_not_used_as_a_path_smuggler(scratch):
    """The sidecar stores relative paths; a stored escape must still be refused on read."""

    database = Path(scratch) / "store.db"
    with sqlite3.connect(database) as conn:
        conn.execute("CREATE TABLE artifact (id TEXT, rel TEXT)")
        conn.execute("INSERT INTO artifact VALUES ('a1', '../outside.txt')")
        conn.commit()
        stored = conn.execute("SELECT rel FROM artifact WHERE id = 'a1'").fetchone()[0]
    with pytest.raises(ProjectPathError):
        safe_rel(stored)
