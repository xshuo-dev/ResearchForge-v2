"""Experiment provenance for P4-08: inputs, seed, dependency lock and log hashes.

The point of this module is that a number in a report can be traced back to the
exact bytes that produced it. Everything here is content addressed: files are
identified by SHA-256, and a manifest is immutable once built.

Deliberately *not* here: any notion of "the experiment ran". The manifest only
records what was fed in and what the runner claims came out; the runner writes the
log and the artifacts, and `verify_manifest` re-hashes them on demand.
"""

from __future__ import annotations
import logging

import hashlib
import json
import os
import platform
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

MANIFEST_VERSION = 1
MAX_INPUT_BYTES = 256 * 1024 * 1024



_log = logging.getLogger(__name__)
class ManifestError(ValueError):
    """Raised when a manifest cannot be built or is internally inconsistent."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 256), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _rel(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path)


def _file_record(path: Path, *, limit: int = MAX_INPUT_BYTES) -> dict[str, Any]:
    if not path.is_file():
        raise ManifestError(f"not a file: {path}")
    size = path.stat().st_size
    if size > limit:
        raise ManifestError(f"input is larger than the {limit} byte limit: {path}")
    return {"path": str(path), "bytes": size, "sha256": sha256_file(path)}


def python_fingerprint() -> dict[str, Any]:
    """A stable description of the interpreter that produced the numbers."""
    packages = {}
    for name in ("numpy", "pandas", "scipy", "sklearn", "matplotlib"):
        try:
            module = __import__(name)
        except Exception:  # noqa: BLE001 - absence is information, not an error
            _log.debug("suppressed exception at %s:%d: %s", __name__, 66, sys.exc_info()[1])
            packages[name] = None
            continue
        packages[name] = getattr(module, "__version__", "unknown")
    return {
        "executable": sys.executable,
        "version": sys.version.split()[0],
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "packages": packages,
    }


@dataclass(frozen=True)
class ExperimentManifest:
    """Immutable provenance for one experiment run."""

    experiment_id: str
    script: str
    seed: int
    inputs: tuple[dict[str, Any], ...] = ()
    params: Mapping[str, Any] = field(default_factory=dict)
    dependency_lock: str | None = None
    log_path: str | None = None
    log_sha256: str | None = None
    outputs: tuple[dict[str, Any], ...] = ()
    python: Mapping[str, Any] = field(default_factory=dict)
    created_at: str = ""
    version: int = MANIFEST_VERSION

    def to_record(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "experimentId": self.experiment_id,
            "script": self.script,
            "seed": self.seed,
            "inputs": list(self.inputs),
            "params": dict(self.params),
            "dependencyLock": self.dependency_lock,
            "log": {"path": self.log_path, "sha256": self.log_sha256},
            "outputs": list(self.outputs),
            "python": dict(self.python),
            "createdAt": self.created_at,
        }

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "ExperimentManifest":
        log = record.get("log") or {}
        manifest = cls(
            experiment_id=str(record["experimentId"]),
            script=str(record["script"]),
            seed=int(record["seed"]),
            inputs=tuple(record.get("inputs") or ()),
            params=dict(record.get("params") or {}),
            dependency_lock=record.get("dependencyLock"),
            log_path=log.get("path"),
            log_sha256=log.get("sha256"),
            outputs=tuple(record.get("outputs") or ()),
            python=dict(record.get("python") or {}),
            created_at=str(record.get("createdAt") or ""),
            version=int(record.get("version") or MANIFEST_VERSION),
        )
        if manifest.version != MANIFEST_VERSION:
            raise ManifestError(f"unsupported manifest version: {manifest.version}")
        if not manifest.experiment_id:
            raise ManifestError("experimentId is required")
        if manifest.seed < 0:
            raise ManifestError("seed must be non-negative")
        return manifest

    def describe(self) -> dict[str, Any]:
        return {
            "experimentId": self.experiment_id,
            "seed": self.seed,
            "inputs": len(self.inputs),
            "outputs": len(self.outputs),
            "dependencyLock": self.dependency_lock,
            "logSha256": (self.log_sha256 or "")[:16],
            "python": self.python.get("version"),
        }


def build_manifest(
    *,
    experiment_id: str,
    script: Path,
    seed: int,
    inputs: Iterable[Path] = (),
    params: Mapping[str, Any] | None = None,
    lock_file: Path | None = None,
) -> ExperimentManifest:
    """Snapshot everything that determines an experiment's result."""
    if not experiment_id:
        raise ManifestError("experiment_id is required")
    if seed < 0:
        raise ManifestError("seed must be non-negative")
    script_record = _file_record(script)
    input_records = tuple(_file_record(path) for path in inputs)
    lock_sha = None
    lock_path = None
    if lock_file is not None:
        record = _file_record(lock_file)
        lock_sha = record["sha256"]
        lock_path = record["path"]
    return ExperimentManifest(
        experiment_id=experiment_id,
        script=script_record["path"],
        seed=seed,
        inputs=input_records,
        params=dict(params or {}),
        dependency_lock=lock_sha or lock_path,
        python=python_fingerprint(),
        created_at=_now(),
    )


def attach_results(
    manifest: ExperimentManifest,
    *,
    log: Path,
    outputs: Iterable[Path],
    root: Path | None = None,
) -> ExperimentManifest:
    """Bind the log and the artifacts to an existing manifest."""
    base = root or Path(manifest.script).parent
    log_record = _file_record(log)
    output_records = []
    for path in outputs:
        record = _file_record(path)
        record["rel"] = _rel(base, path)
        output_records.append(record)
    return ExperimentManifest(
        **{**manifest.__dict__, "log_path": log_record["path"], "log_sha256": log_record["sha256"], "outputs": tuple(output_records)}
    )


def verify_manifest(manifest: ExperimentManifest) -> dict[str, Any]:
    """Re-hash everything the manifest claims, without trusting any of it."""
    problems: list[str] = []
    if manifest.log_path and manifest.log_sha256:
        path = Path(manifest.log_path)
        if not path.is_file():
            problems.append(f"log is missing: {manifest.log_path}")
        elif sha256_file(path) != manifest.log_sha256:
            problems.append("log hash changed since the run")
    for item in manifest.inputs:
        path = Path(item["path"])
        if not path.is_file():
            problems.append(f"input is missing: {item['path']}")
        elif sha256_file(path) != item["sha256"]:
            problems.append(f"input changed since the run: {item['path']}")
    for item in manifest.outputs:
        path = Path(item["path"])
        if not path.is_file():
            problems.append(f"output is missing: {item['path']}")
        elif sha256_file(path) != item["sha256"]:
            problems.append(f"output changed since the run: {item['path']}")
    return {
        "experimentId": manifest.experiment_id,
        "ok": not problems,
        "problems": problems,
        "inputs": len(manifest.inputs),
        "outputs": len(manifest.outputs),
    }


def lock_packages(names: Iterable[str]) -> str:
    """A tiny lock file: ``name==version`` per line, sorted, for the given modules."""
    lines = []
    for name in sorted(set(names)):
        try:
            module = __import__(name)
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            _log.debug("suppressed exception at %s:%d: %s", __name__, 239, sys.exc_info()[1])
            lines.append(f"# {name}: not importable ({type(exc).__name__})")
            continue
        lines.append(f"{name}=={getattr(module, '__version__', 'unknown')}")
    return "\n".join(lines) + "\n"


def write_manifest(manifest: ExperimentManifest, path: Path) -> dict[str, Any]:
    payload = json.dumps(manifest.to_record(), indent=2, sort_keys=True, ensure_ascii=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(payload + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return {"path": str(path), "bytes": len(payload), "sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest()}


__all__ = [
    "MANIFEST_VERSION",
    "ManifestError",
    "ExperimentManifest",
    "attach_results",
    "build_manifest",
    "lock_packages",
    "python_fingerprint",
    "sha256_file",
    "verify_manifest",
    "write_manifest",
]
