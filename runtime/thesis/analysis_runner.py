"""RC16 isolated analysis runner.

Executed as a separate, isolated Python process (``python -I analysis_runner.py``) with the
run directory as cwd. It reads ``meta.json`` (dataset path/kind) and ``code.py`` (user code),
loads the dataset into a pandas DataFrame ``df``, executes the user code in a fresh namespace,
and writes ``result.json`` (the user's ``result`` variable) and ``manifest.json`` (hashes of
any output artifacts the code produced).

This process computes real results; it never fabricates data. A failure in the user code
raises out of this script so the parent records an ``error`` run.
"""

from __future__ import annotations
import logging

import hashlib
import json
import pathlib
import sys

import pandas as pd

RESERVED = {"meta.json", "code.py", "result.json", "manifest.json"}



_log = logging.getLogger(__name__)
def _sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load(path: str, kind: str) -> pd.DataFrame:
    if kind == "tsv":
        return pd.read_csv(path, sep="\t")
    if kind == "json":
        return pd.read_json(path)
    if kind in ("xlsx", "xls"):
        return pd.read_excel(path)
    return pd.read_csv(path)


def main() -> int:
    cwd = pathlib.Path.cwd()
    meta = json.loads((cwd / "meta.json").read_text(encoding="utf-8"))
    code = (cwd / "code.py").read_text(encoding="utf-8")
    frame = _load(meta["path"], str(meta.get("kind") or "csv"))

    namespace = {"df": frame, "pd": pd, "result": None, "__name__": "__analysis__"}
    exec(compile(code, "user_code.py", "exec"), namespace)

    result = namespace.get("result")
    try:
        payload = json.dumps(result, ensure_ascii=False, default=str)
    except Exception as error:  # pragma: no cover - defensive  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
        _log.debug("suppressed exception at %s:%d: %s", __name__, 55, sys.exc_info()[1])
        payload = json.dumps({"unserializable": str(result), "error":str(error)})
    (cwd / "result.json").write_text(payload, encoding="utf-8")

    manifest = []
    for path in sorted(cwd.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(cwd).as_posix()
        if rel in RESERVED or rel.startswith("__pycache__"):
            continue
        manifest.append({"path": rel, "sha256": _sha256(path), "size_bytes": path.stat().st_size})
    (cwd / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )
    print("RF_ANALYSIS_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
