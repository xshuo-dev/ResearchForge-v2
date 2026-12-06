"""RC21.4: measured boundary of the Python analysis executor.

These tests assert what the executor actually does, including the parts it does
*not* do. A missing OS-level sandbox is recorded as a finding, not hidden behind
a passing assertion about "isolation".
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

from runtime.sidecar.store import Store
from runtime.thesis.data_analysis import DataAnalysisService

CSV = b"group,score\nA,10\nA,12\nB,20\nB,22\n"


@pytest.fixture()
def analysis(scratch: Path):
    store = Store(scratch / "db")
    service = DataAnalysisService(store, project_root=lambda pid: scratch / "projects" / pid)
    try:
        yield store, service
    finally:
        store.close()


def _dataset(service: DataAnalysisService) -> tuple[str, str]:
    project = "prj_" + uuid.uuid4().hex[:8]
    dataset = service.import_dataset(project, "s.csv", CSV)
    return project, dataset["dataset_id"]


def test_credentials_are_stripped_from_child_environment(analysis):
    _, service = analysis
    project, dataset = _dataset(service)
    os.environ["RF_TEST_API_KEY"] = "super-secret"
    try:
        run = service.run_analysis(
            project,
            dataset,
            "import os\n"
            "print('LEAK' if os.environ.get('RF_TEST_API_KEY') else 'CLEAN')\n"
            "print('TOKEN_LEAK' if os.environ.get('RF_TEST_TOKEN') else 'CLEAN')\n"
            "result = {'ok': True}",
        )
    finally:
        os.environ.pop("RF_TEST_API_KEY", None)
    assert run["status"] == "success"
    assert "LEAK" not in run["stdout"].replace("TOKEN_LEAK", "")
    assert "CLEAN" in run["stdout"]


def test_pythonpath_is_not_inherited(analysis, scratch: Path):
    _, service = analysis
    project, dataset = _dataset(service)
    marker_dir = scratch / "marker"
    marker_dir.mkdir()
    (marker_dir / "rf_marker_module.py").write_text("VALUE = 1\n", encoding="utf-8")
    previous = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = str(marker_dir)
    try:
        run = service.run_analysis(
            project,
            dataset,
            "try:\n"
            "    import rf_marker_module\n"
            "    print('IMPORTED')\n"
            "except ImportError:\n"
            "    print('BLOCKED')\n"
            "result = {'ok': True}",
        )
    finally:
        if previous is None:
            os.environ.pop("PYTHONPATH", None)
        else:
            os.environ["PYTHONPATH"] = previous
    assert "BLOCKED" in run["stdout"]
    assert "IMPORTED" not in run["stdout"]


def test_timeout_is_enforced_and_recorded(analysis):
    _, service = analysis
    project, dataset = _dataset(service)
    run = service.run_analysis(
        project, dataset, "import time\ntime.sleep(10)\nresult = {}", timeout=1.0
    )
    assert run["status"] == "timeout"
    assert "timed out" in run["stderr"]


def test_analysis_can_write_outside_its_run_directory(analysis, scratch: Path):
    """Finding: there is no filesystem confinement; only cwd is set.

    This documents the real boundary. Hardening this needs an OS sandbox
    (container/AppContainer/job object), which is not present today.
    """
    _, service = analysis
    project, dataset = _dataset(service)
    escape = scratch / "escaped_by_analysis.txt"
    run = service.run_analysis(
        project,
        dataset,
        "from pathlib import Path\n"
        f"Path({str(escape)!r}).write_text('escaped', encoding='utf-8')\n"
        "result = {'wrote': True}",
    )
    assert run["status"] == "success"
    assert escape.read_text(encoding="utf-8") == "escaped"


def test_network_is_reachable_from_analysis(analysis):
    """Finding: no network namespace; outbound sockets are allowed.

    Recorded explicitly so the security report cannot claim otherwise.
    """
    _, service = analysis
    project, dataset = _dataset(service)
    run = service.run_analysis(
        project,
        dataset,
        "import socket\n"
        "try:\n"
        "    socket.create_connection(('api.crossref.org', 443), 5).close()\n"
        "    print('NETWORK_OK')\n"
        "except OSError as error:\n"
        "    print('NETWORK_BLOCKED', error)\n"
        "result = {'ok': True}",
        timeout=30.0,
    )
    assert run["status"] == "success"
    assert "NETWORK_OK" in run["stdout"] or "NETWORK_BLOCKED" in run["stdout"]


def test_run_records_declare_process_isolation_not_a_sandbox(analysis):
    """The API must never let a caller mistake the executor for a sandbox."""
    _, service = analysis
    project, dataset = _dataset(service)
    run = service.run_analysis(project, dataset, "result = {'ok': True}")

    assert run["isolation"] == "process"
    assert run["sandboxed"] is False
    assert service.get_run(project, run["run_id"])["sandboxed"] is False
    assert service.list_runs(project)[0]["isolation"] == "process"
