"""P7-19: a build that can be repeated, plus the documented response to a bad dependency.

Two runs of the same sources must produce byte-identical bundles; if they do not, the
pipeline is not reproducible and the release cannot be audited. The toolchain versions are
recorded next to the digests so a future reader can tell whether a difference came from
the code or from the compiler.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node") or "node"
CARGO = ROOT / ".tools" / "cargo" / "bin" / "cargo.exe"
TARGETS = ("apps/web", "apps/desktop")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def version_of(command: list[str]) -> str:
    finished = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    text = (finished.stdout or finished.stderr).strip().splitlines()
    return text[0] if text else f"exit {finished.returncode}"


def build_once(app: str, attempt: int) -> dict:
    script = ROOT / app / "scripts" / "build.mjs"
    finished = subprocess.run(
        [NODE, str(script)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(ROOT),  # the build script resolves sources relative to the repository root
    )
    if finished.returncode != 0:
        raise SystemExit(f"{app} build failed on attempt {attempt}: {finished.stdout}{finished.stderr}")
    dist = ROOT / app / "dist"
    files = sorted(path for path in dist.rglob("*") if path.is_file())
    return {
        "attempt": attempt,
        "output": finished.stdout.strip().splitlines()[-1] if finished.stdout.strip() else "",
        "files": {str(path.relative_to(dist)).replace("\\", "/"): sha256(path) for path in files},
    }


def main() -> int:
    report: dict = {"ok": True, "toolchain": {}, "apps": {}}
    report["toolchain"]["node"] = version_of([NODE, "--version"])
    report["toolchain"]["python"] = sys.version.split()[0]
    if CARGO.is_file():
        report["toolchain"]["cargo"] = version_of([str(CARGO), "--version"])
    else:
        report["toolchain"]["cargo"] = "not available"

    for app in TARGETS:
        first = build_once(app, 1)
        second = build_once(app, 2)
        identical = first["files"] == second["files"]
        differing = [name for name, digest in first["files"].items() if second["files"].get(name) != digest]
        report["apps"][app] = {
            "differing": differing,
            "files": first["files"],
            "secondFiles": second["files"],
            "identical": identical,
            "sizeBytes": sum((ROOT / app / "dist" / name).stat().st_size for name in first["files"]),
            "secondRunOutput": second["output"],
        }
        if not identical:
            report["ok"] = False

    report["command"] = "node apps/<app>/scripts/build.mjs (rollup, in process)"
    report["note"] = (
        "the bundle is compiled by rollup in the node process; no esbuild or vite binary is "
        "spawned, because spawned helpers cannot start in this harness"
    )
    target = ROOT / "evidence" / "p7_reproducible_build.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": report["ok"], "apps": {name: data["identical"] for name, data in report["apps"].items()}}))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
