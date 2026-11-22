"""Assemble the shipped Python runtime for the desktop shell (rc1).

The developer virtualenv is never copied: the runtime is built from a *fresh*
CPython installation plus the pinned distributions in
`runtime/requirements-desktop.txt`. Every step is repeatable on another Windows
machine as long as the same CPython patch release and the lock file are used.

Usage:
    python scripts/rc1_build_runtime.py --out .work/rc1/payload
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SKIP_NAMES = {"__pycache__", ".pytest_cache", ".mypy_cache"}


def _rm(path: pathlib.Path) -> None:
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)


def _sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_tree(source: pathlib.Path, target: pathlib.Path) -> int:
    count = 0
    for item in source.rglob("*"):
        if any(part in SKIP_NAMES for part in item.parts):
            continue
        relative = item.relative_to(source)
        destination = target / relative
        if item.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, destination)
        count += 1
    return count


def _python_version(python: pathlib.Path) -> str:
    result = subprocess.run(
        [str(python), "-I", "-c", "import sys;print(sys.version.split()[0])"],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "PYTHONNOUSERSITE": "1"},
    )
    if result.returncode != 0:
        raise SystemExit(f"interpreter probe failed: {result.returncode} {result.stderr[-800:]}")
    return result.stdout.strip()


def _base_interpreter() -> pathlib.Path:
    """The interpreter that created .venv; uv keeps it outside the repository."""

    probe = subprocess.run(
        [str(ROOT / ".venv" / "Scripts" / "python.exe"), "-c", "import sys;print(sys.base_prefix)"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if probe.returncode != 0:
        raise SystemExit(f"cannot resolve the base interpreter: {probe.stderr[-800:]}")
    return pathlib.Path(probe.stdout.strip())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, help="payload directory to fill (python/ + runtime/)")
    parser.add_argument("--source-python", default="", help="CPython installation to copy (default: the venv base)")
    parser.add_argument("--lock", default=str(ROOT / "runtime" / "requirements-desktop.txt"))
    parser.add_argument("--skip-install", action="store_true", help="reuse the site-packages already installed")
    args = parser.parse_args()

    payload = pathlib.Path(args.out).resolve()
    payload.mkdir(parents=True, exist_ok=True)
    python_dir = payload / "python"
    started = time.time()

    source = pathlib.Path(args.source_python) if args.source_python else _base_interpreter()
    if not (source / "python.exe").is_file():
        raise SystemExit(f"source interpreter has no python.exe: {source}")
    reused = args.skip_install and (python_dir / "python.exe").is_file()
    if reused:
        print(json.dumps({"step": "reuse-python", "path": str(python_dir)}))
        copied = 0
    else:
        print(json.dumps({"step": "copy-base", "source": str(source)}))
        _rm(python_dir)
        copied = _copy_tree(source, python_dir)
    # Start from a clean site-packages: the lock file is the only source of truth.
    site = python_dir / "Lib" / "site-packages"
    if not reused:
        _rm(site)
    site.mkdir(parents=True, exist_ok=True)
    # uv marks its interpreters EXTERNALLY-MANAGED (PEP 668). This copy is a private
    # distribution owned by the product, so the marker is removed here rather than
    # relying on --break-system-packages, which would also allow edits elsewhere.
    for marker in (python_dir / "Lib" / "EXTERNALLY-MANAGED", site / "EXTERNALLY-MANAGED"):
        if marker.exists():
            marker.unlink()

    python = python_dir / "python.exe"

    # python-build-standalone ships without pip, so a fresh runtime has to bootstrap
    # it. ensurepip is tried first; get-pip.py is the documented fallback.
    have_pip = subprocess.run(
        [str(python), "-I", "-c", "import pip;print(pip.__version__)"],
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, "PYTHONNOUSERSITE": "1"},
    )
    if have_pip.returncode != 0:
        print(json.dumps({"step": "bootstrap-pip"}))
        ensure = subprocess.run(
            [str(python), "-I", "-m", "ensurepip", "--default-pip"],
            capture_output=True,
            text=True,
            timeout=600,
            env={**os.environ, "PYTHONNOUSERSITE": "1"},
        )
        if ensure.returncode != 0:
            import urllib.request

            url = "https://bootstrap.pypa.io/get-pip.py"
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(url, timeout=120) as response:
                script = response.read()
            (payload / "get-pip.py").write_bytes(script)
            fetch = subprocess.run(
                [str(python), "-I", str(payload / "get-pip.py"), "--no-warn-script-location"],
                capture_output=True,
                text=True,
                timeout=900,
                env={**os.environ, "PYTHONNOUSERSITE": "1", "PIP_NO_INPUT": "1"},
            )
            if fetch.returncode != 0:
                raise SystemExit(
                    "cannot bootstrap pip:\n" + ensure.stderr[-1500:] + "\n" + fetch.stderr[-2500:]
                )
        pip_probe = subprocess.run(
            [str(python), "-I", "-c", "import pip;print(pip.__version__)"],
            capture_output=True,
            text=True,
            timeout=120,
            env={**os.environ, "PYTHONNOUSERSITE": "1"},
        )
        print(json.dumps({"step": "pip", "version": pip_probe.stdout.strip(), "rc": pip_probe.returncode}))

    if args.skip_install:
        print(json.dumps({"step": "install-skipped"}))
        install = subprocess.CompletedProcess(args=[], returncode=0, stdout="skipped", stderr="")
    else:
        pip_argv = [
            str(python),
            "-I",
            "-m",
            "pip",
            "install",
            "--no-cache-dir",
            "--disable-pip-version-check",
            "--index-url",
            "https://pypi.org/simple",
            # func-timeout publishes an sdist only; the wheel in .wheels was built from
            # that sdist by scripts/build_sdist_wheel.py, so the build stays binary-only.
            "--find-links",
            str(ROOT / ".wheels"),
            "--no-warn-script-location",
            "--only-binary=:all:",
            "--break-system-packages",
            # A truncated index response or a dropped connection is a transport
            # problem, not a missing package: retry the resolution with a generous
            # per-request timeout before declaring the lock unresolvable.
            "--retries",
            "10",
            "--timeout",
            "120",
            # The lock file already is the full closure (scripts/p7_runtime_closure.py
            # walks metadata.requires). Resolving again would reject the deliberate
            # filelock override that P7-02 recorded for litellm.
            "--no-deps",
            "-r",
            args.lock,
        ]
        pip_env = {
            **os.environ,
            "PYTHONNOUSERSITE": "1",
            "PIP_NO_INPUT": "1",
            # Ignore any machine-wide pip.ini: a mirror that lags behind PyPI fails
            # the lock file on packages that do exist (agent-client-protocol).
            "PIP_INDEX_URL": "https://pypi.org/simple",
            "PIP_CONFIG_FILE": "nul" if os.name == "nt" else os.devnull,
        }
        install = None
        last = None
        for attempt in range(1, 4):
            print(json.dumps({"step": "pip", "attempt": attempt}))
            last = subprocess.run(
                pip_argv,
                capture_output=True,
                text=True,
                timeout=3600,
                env=pip_env,
            )
            if last.returncode == 0:
                install = last
                break
            tail = last.stdout[-600:] + "\n--- stderr ---\n" + last.stderr[-2000:]
            print(json.dumps({"step": "pip-failed", "attempt": attempt, "tail": tail[-2500:]}))
        install = install or last
    if install.returncode != 0:
        raise SystemExit(
            "pip install failed:\n"
            + install.stdout[-2000:]
            + "\n--- stderr ---\n"
            + install.stderr[-4000:]
        )

    # Runtime sources travel next to the interpreter so `-m runtime.sidecar`
    # resolves from the package itself, not from a checkout.
    runtime_target = payload / "runtime"
    _rm(runtime_target)
    runtime_files = _copy_tree(ROOT / "runtime", runtime_target)
    shutil.copy2(args.lock, payload / "requirements-desktop.txt")

    version = _python_version(python)
    smoke_env = {
        **os.environ,
        "PYTHONPATH": str(payload),
        "PYTHONNOUSERSITE": "1",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    }
    # No -I here: isolated mode drops PYTHONPATH, and the packaged layout puts
    # `runtime/` on PYTHONPATH instead of inside site-packages.
    smoke = subprocess.run(
        [
            str(python),
            "-c",
            "import runtime.sidecar, openhands, langgraph, matplotlib, docx, pypdf;"
            "print('SMOKE_OK', openhands.__name__)",
        ],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=payload,
        env=smoke_env,
    )
    if smoke.returncode != 0:
        raise SystemExit(f"runtime smoke import failed: {smoke.stderr[-3000:]}")

    receipt = {
        "pythonVersion": version,
        "pythonPath": str(python),
        "sourceInterpreter": str(source),
        "baseFilesCopied": copied,
        "runtimeFiles": runtime_files,
        "lockedDistributions": len(
            [line for line in pathlib.Path(args.lock).read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
        ),
        "lockSha256": _sha256(pathlib.Path(args.lock)),
        "smoke": smoke.stdout.strip(),
        "seconds": round(time.time() - started, 1),
        "pipTail": install.stdout.strip().splitlines()[-1] if install.stdout.strip() else "",
    }
    (payload / "RUNTIME.json").write_text(json.dumps(receipt, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"ok": True, **receipt}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
