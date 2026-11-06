"""Shared fixtures for the runtime-integration tests.

NOTE: pytest's built-in ``tmp_path`` is unusable in this workspace (the sandbox
ACL on any directory pytest creates under its basetemp denies re-listing, so
``pytest_sessionfinish`` raises ``PermissionError: [WinError 5]``). The tmpdir
plugin is disabled in ``pytest.ini`` and ``task_workspace`` builds its own
directory under ``.work/`` instead.
"""

from __future__ import annotations

import shutil
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return ROOT


@pytest.fixture()
def task_workspace(repo_root: Path):
    workspace = repo_root / ".work" / f"t-{uuid.uuid4().hex[:12]}" / "workspace"
    workspace.mkdir(parents=True)
    try:
        yield workspace
    finally:
        shutil.rmtree(workspace.parent, ignore_errors=True)
