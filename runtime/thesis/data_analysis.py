"""RC16 Data Analysis & Experiment Engine.

Real data import (CSV/TSV/JSON/XLSX), real isolated Python execution of analysis code,
deterministic statistical helpers, chart artifacts and reproducible run records. Every result
is computed in a separate process against real uploaded data; nothing here fabricates numbers.
"""

from __future__ import annotations
import logging

import hashlib
import json
import os
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

RUNNER_VERSION = "rc16-1"
SUPPORTED_KINDS = frozenset({"csv", "tsv", "json", "xlsx", "xls"})
CHART_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".svg", ".pdf"})

# RC21-F2: the executor is a separate *process*, not an OS sandbox. The API says so
# explicitly so no surface (UI, report, or downstream agent) can imply otherwise.
ISOLATION_MODE = "process"
SANDBOXED = False



_log = logging.getLogger(__name__)
class DataAnalysisError(ValueError):
    """A dataset or analysis request the engine refuses."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _kind_from_name(name: str) -> str:
    suffix = Path(name).suffix.lower().lstrip(".")
    if suffix in SUPPORTED_KINDS:
        return suffix
    raise DataAnalysisError(f"unsupported dataset type: {suffix or '(none)'}")


def _child_env() -> dict[str, str]:
    """A subprocess environment that keeps the interpreter working but drops credentials.

    Analysis code runs with the runtime it needs, but API keys/tokens/secrets are stripped so
    user analysis code cannot read provider credentials out of the environment.
    """
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if any(marker in upper for marker in ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")):
            continue
        env[key] = value
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _annotate(run: dict[str, Any]) -> dict[str, Any]:
    """Attach the honest execution-boundary metadata to a persisted run record."""
    annotated = dict(run)
    annotated["isolation"] = ISOLATION_MODE
    annotated["sandboxed"] = SANDBOXED
    return annotated


class DataAnalysisService:
    """Import datasets and run real, isolated analyses over them."""

    def __init__(self, store: Any, *, project_root: Callable[[str], Path] | None = None) -> None:
        self.store = store
        self._project_root = project_root

    # ------------------------------------------------------------------ paths
    def _root(self, project_id: str) -> Path:
        if self._project_root is not None:
            root = Path(self._project_root(project_id))
        else:
            try:
                from runtime.harness.projectfs import project_root as _pr  # type: ignore
            except ImportError:  # pragma: no cover
                from ..harness.projectfs import project_root as _pr  # type: ignore
            root = Path(_pr(self.store, project_id))
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _runner(self) -> Path:
        return Path(__file__).with_name("analysis_runner.py")

    # ------------------------------------------------------------------ datasets
    def import_dataset(
        self,
        project_id: str,
        filename: str,
        data: bytes,
        *,
        kind: str | None = None,
        created_by: str = "",
    ) -> dict[str, Any]:
        """Store a real dataset file, hash it and record its shape/columns.

        The file is written verbatim and its sha256 is computed from the exact bytes. Metadata
        (row count, columns) is read with pandas; an unparseable file is refused instead of
        being recorded with fabricated metadata.
        """
        if not data:
            raise DataAnalysisError("dataset file is empty")
        resolved_kind = (kind or _kind_from_name(filename)).lower()
        if resolved_kind not in SUPPORTED_KINDS:
            raise DataAnalysisError(f"unsupported dataset kind: {resolved_kind}")
        dataset_id = "ds_" + uuid.uuid4().hex[:12]
        directory = self._root(project_id) / "datasets" / dataset_id
        directory.mkdir(parents=True, exist_ok=True)
        safe_name = Path(filename or f"dataset.{resolved_kind}").name
        path = directory / safe_name
        path.write_bytes(data)

        import pandas as pd  # local import: engine only needs pandas when importing

        try:
            if resolved_kind == "tsv":
                frame = pd.read_csv(path, sep="\t")
            elif resolved_kind == "json":
                frame = pd.read_json(path)
            elif resolved_kind in ("xlsx", "xls"):
                frame = pd.read_excel(path)
            else:
                frame = pd.read_csv(path)
        except Exception as error:  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
            _log.debug("suppressed exception at %s:%d: %s", __name__, 139, sys.exc_info()[1])
            path.unlink(missing_ok=True)
            raise DataAnalysisError(f"cannot parse dataset: {error}") from error

        digest = _sha256_bytes(data)
        record = self.store.create_analysis_dataset(
            project_id,
            dataset_id,
            name=safe_name,
            kind=resolved_kind,
            path=str(path),
            sha256=digest,
            rows_count=int(len(frame)),
            columns=[str(c) for c in frame.columns],
            created_by=created_by,
        )
        return record

    def get_dataset(self, project_id: str, dataset_id: str) -> dict[str, Any]:
        return self.store.get_analysis_dataset(project_id, dataset_id)

    def list_datasets(self, project_id: str) -> list[dict[str, Any]]:
        return self.store.list_analysis_datasets(project_id)

    # ------------------------------------------------------------------ execution
    def run_analysis(
        self,
        project_id: str,
        dataset_id: str,
        code: str,
        *,
        timeout: float = 30.0,
        created_by: str = "",
    ) -> dict[str, Any]:
        """Run real analysis code in an isolated subprocess and persist the outcome.

        The code has a pandas DataFrame available as ``df``; whatever it assigns to ``result``
        is returned as JSON. Files written into the run directory become hashed artifacts.
        A timeout or non-zero exit is recorded with status ``timeout``/``error`` - never as a
        fabricated success.
        """
        dataset = self.store.get_analysis_dataset(project_id, dataset_id)
        source_path = Path(dataset["path"])
        if not source_path.exists():
            raise DataAnalysisError(f"dataset file is missing on disk: {source_path}")
        if not (code or "").strip():
            raise DataAnalysisError("analysis code is empty")

        run_id = "run_" + uuid.uuid4().hex[:12]
        run_dir = self._root(project_id) / "analysis" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "meta.json").write_text(
            json.dumps({"path": str(source_path), "kind": dataset["kind"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        (run_dir / "code.py").write_text(code, encoding="utf-8")
        reproducibility_key = _sha256_text(
            f"{RUNNER_VERSION}|{dataset.get('sha256','')}|{code}"
        )

        started = datetime.now(timezone.utc)
        status = "success"
        stdout = ""
        stderr = ""
        result: Any = {}
        try:
            completed = subprocess.run(
                [sys.executable, "-I", str(self._runner())],
                cwd=str(run_dir),
                capture_output=True,
                text=True,
                timeout=timeout,
                env=_child_env(),
            )
            stdout = completed.stdout or ""
            stderr = completed.stderr or ""
            if completed.returncode != 0:
                status = "error"
            else:
                status = "success"
        except subprocess.TimeoutExpired as error:
            status = "timeout"
            stdout = (error.stdout or "") if isinstance(error.stdout, str) else ""
            stderr = f"analysis timed out after {timeout}s"
        elapsed_ms = int((datetime.now(timezone.utc) - started).total_seconds() * 1000)

        artifacts: list[dict[str, Any]] = []
        if status == "success":
            result_path = run_dir / "result.json"
            if result_path.exists():
                try:
                    result = json.loads(result_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    result = {"raw": result_path.read_text(encoding="utf-8")}
            manifest_path = run_dir / "manifest.json"
            if manifest_path.exists():
                try:
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    manifest = []
                for entry in manifest:
                    rel = str(entry.get("path") or "")
                    artifact_kind = "chart" if Path(rel).suffix.lower() in CHART_SUFFIXES else "file"
                    artifacts.append(
                        {"path": rel, "sha256": entry.get("sha256", ""),
                         "size_bytes": int(entry.get("size_bytes", 0)), "kind": artifact_kind}
                    )

        run = self.store.create_analysis_run(
            project_id,
            run_id,
            dataset_id=dataset_id,
            code=code,
            code_sha256=_sha256_text(code),
            status=status,
            result=result,
            stdout=stdout,
            stderr=stderr,
            elapsed_ms=elapsed_ms,
            reproducibility_key=reproducibility_key,
            runner_version=RUNNER_VERSION,
            created_by=created_by,
        )
        for entry in artifacts:
            self.store.add_analysis_artifact(
                project_id,
                "art_" + uuid.uuid4().hex[:12],
                run_id=run_id,
                kind=entry["kind"],
                path=entry["path"],
                sha256=entry["sha256"],
                size_bytes=entry["size_bytes"],
            )
        return _annotate(run)

    def get_run(self, project_id: str, run_id: str) -> dict[str, Any]:
        return _annotate(self.store.get_analysis_run(project_id, run_id))

    def list_runs(self, project_id: str, *, dataset_id: str | None = None) -> list[dict[str, Any]]:
        return [
            _annotate(run)
            for run in self.store.list_analysis_runs(project_id, dataset_id=dataset_id)
        ]

    def list_artifacts(self, project_id: str, *, run_id: str | None = None) -> list[dict[str, Any]]:
        return self.store.list_analysis_artifacts(project_id, run_id=run_id)

    def rerun(self, project_id: str, run_id: str, *, timeout: float = 30.0) -> dict[str, Any]:
        """Re-execute a stored run's code against its dataset, producing a new run record."""
        run = self.store.get_analysis_run(project_id, run_id)
        if not run.get("dataset_id"):
            raise DataAnalysisError("run has no dataset to reproduce")
        return self.run_analysis(
            project_id, run["dataset_id"], run["code"], timeout=timeout
        )

    # ------------------------------------------------------------------ statistical helpers
    def descriptive_statistics(
        self, project_id: str, dataset_id: str, columns: list[str] | None = None, *,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        target = json.dumps(list(columns or []))
        code = (
            "import json\n"
            f"cols = {target}\n"
            "frame = df[cols] if cols else df\n"
            "frame = frame.select_dtypes(include='number')\n"
            "result = json.loads(frame.describe().to_json())\n"
        )
        return self.run_analysis(project_id, dataset_id, code, timeout=timeout)

    def correlation(
        self, project_id: str, dataset_id: str, column_x: str, column_y: str, *,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        code = (
            "import json\n"
            f"pair = df[[{column_x!r}, {column_y!r}]].dropna()\n"
            "result = {\n"
            f"  'column_x': {column_x!r},\n"
            f"  'column_y': {column_y!r},\n"
            "  'pearson': float(pair.corr(method='pearson').iloc[0, 1]),\n"
            "  'spearman': float(pair.corr(method='spearman').iloc[0, 1]),\n"
            "  'n': int(len(pair)),\n"
            "}\n"
        )
        return self.run_analysis(project_id, dataset_id, code, timeout=timeout)

    def t_test_independent(
        self, project_id: str, dataset_id: str, value_column: str, group_column: str,
        group_a: str, group_b: str, *, timeout: float = 30.0,
    ) -> dict[str, Any]:
        code = (
            "import json\n"
            "from scipy import stats\n"
            f"a = df[df[{group_column!r}] == {group_a!r}][{value_column!r}].dropna()\n"
            f"b = df[df[{group_column!r}] == {group_b!r}][{value_column!r}].dropna()\n"
            "if len(a) == 0 or len(b) == 0:\n"
            "    raise ValueError('one comparison group has no observations')\n"
            "t, p = stats.ttest_ind(a, b, equal_var=False)\n"
            "result = {\n"
            f"  'value_column': {value_column!r},\n"
            f"  'group_column': {group_column!r},\n"
            f"  'group_a': {group_a!r},\n"
            f"  'group_b': {group_b!r},\n"
            "  't_statistic': float(t),\n"
            "  'p_value': float(p),\n"
            "  'n_a': int(len(a)),\n"
            "  'n_b': int(len(b)),\n"
            "}\n"
        )
        return self.run_analysis(project_id, dataset_id, code, timeout=timeout)

    def rigorous_comparison(
        self, project_id: str, dataset_id: str, value_column: str, group_column: str,
        group_a: str, group_b: str, *, timeout: float = 30.0,
    ) -> dict[str, Any]:
        """Two-group comparison with effect sizes, CIs, assumption checks and limitations.

        All numbers are computed from the uploaded data in the isolated child
        process; no values are fabricated or copied from a model response.
        """
        code = (
            "import json\n"
            "from runtime.thesis.statistical_rigor import rigorous_group_report\n"
            f"a = df[df[{group_column!r}] == {group_a!r}][{value_column!r}].dropna().tolist()\n"
            f"b = df[df[{group_column!r}] == {group_b!r}][{value_column!r}].dropna().tolist()\n"
            "if len(a) < 2 or len(b) < 2:\n"
            "    raise ValueError('each group needs at least two observations')\n"
            "result = rigorous_group_report(a, b, label_a=" + repr(group_a) + ", label_b=" + repr(group_b) + ")\n"
        )
        return self.run_analysis(project_id, dataset_id, code, timeout=timeout)

    def plot_histogram(
        self, project_id: str, dataset_id: str, column: str, *, timeout: float = 60.0,
    ) -> dict[str, Any]:
        code = (
            "import matplotlib\n"
            "matplotlib.use('Agg')\n"
            "import matplotlib.pyplot as plt\n"
            f"series = df[{column!r}].dropna()\n"
            "fig, ax = plt.subplots()\n"
            "ax.hist(series, bins=10)\n"
            f"ax.set_title('Histogram of {column}')\n"
            f"ax.set_xlabel({column!r})\n"
            "ax.set_ylabel('Count')\n"
            "fig.savefig('histogram.png')\n"
            "plt.close(fig)\n"
            "result = {'column': " + repr(column) + ", 'n': int(len(series))}\n"
        )
        return self.run_analysis(project_id, dataset_id, code, timeout=timeout)
