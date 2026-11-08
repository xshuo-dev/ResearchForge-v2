"""Root fixtures for every test directory.

``tmp_path`` is unusable in this workspace (pytest's basetemp directory cannot be
re-listed under the local ACL, so ``pytest_sessionfinish`` raises
``PermissionError: [WinError 5]``). The tmpdir plugin is disabled in
``pytest.ini`` and ``scratch`` builds directories under ``.work/`` instead.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Anything that calls tempfile.mkdtemp() must not litter the repository: the sidecar
# helpers redirect TEMP into the workspace, which would otherwise leave tmp* directories
# next to the source tree and break `git add`.
_TMP = ROOT / ".work" / "tmp"
_TMP.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(_TMP)


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return ROOT


@pytest.fixture()
def scratch(repo_root: Path):
    """A disposable directory outside the source tree."""
    base = repo_root / ".work" / f"s-{uuid.uuid4().hex[:12]}"
    base.mkdir(parents=True)
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


@pytest.fixture()
def task_workspace(repo_root: Path):
    workspace = repo_root / ".work" / f"t-{uuid.uuid4().hex[:12]}" / "workspace"
    workspace.mkdir(parents=True)
    try:
        yield workspace
    finally:
        shutil.rmtree(workspace.parent, ignore_errors=True)


@pytest.fixture(scope="session")
def scratch_session(repo_root: Path):
    """Session-wide disposable directory (for fixtures that start servers)."""
    base = repo_root / ".work" / f"ss-{uuid.uuid4().hex[:8]}"
    base.mkdir(parents=True)
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)
