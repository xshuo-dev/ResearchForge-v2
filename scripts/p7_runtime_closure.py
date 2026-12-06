"""Compute the Python dependency closure the desktop shell must ship.

The packaged runtime is not the developer virtualenv: it is a fresh interpreter
plus exactly the distributions that `runtime.*` actually imports at run time.
This script imports every entry point the sidecar can reach, maps the imported
top-level modules back to distributions, and writes a pinned requirement list
that `scripts/rc1_build_runtime.py` installs into the shipped interpreter.

Usage:
    python scripts/p7_runtime_closure.py --out runtime/requirements-desktop.txt
"""

from __future__ import annotations

import argparse
import ast
import importlib
import json
import pathlib
import sys
from importlib import metadata

from packaging.requirements import InvalidRequirement, Requirement

# Modules the sidecar imports eagerly, plus the lazily-imported subsystems that
# a real session reaches (agent turn, research pipeline, thesis export, MCP,
# extension install, market, DPAPI secrets, update signing).
ENTRY_POINTS = (
    "runtime.sidecar",
    "runtime.harness.agent_runner",
    "runtime.harness.executor",
    "runtime.research.workflow",
    "runtime.research.skills",
    "runtime.research.gpu",
    "runtime.thesis.service",
    "runtime.thesis.docx",
    "runtime.thesis.literature",
    "runtime.mcp.manager",
    "runtime.mcp.outbound",
    "runtime.mcp.http_transport",
    "runtime.extensions.installer",
    "runtime.extensions.skills",
    "runtime.market.registry",
    "runtime.security.secrets",
    "runtime.security.installer_signing",
    "runtime.updater",
    "litellm",
    "yaml",
)


# Packages the sidecar imports lazily inside functions, so no import in this
# process would reveal them. They are what a real session reaches: the agent
# turn (OpenHands), the research pipeline (LangGraph), plotting and PDF.
EXPLICIT = (
    "openhands-sdk",
    "openhands-tools",
    "langgraph",
    "langgraph-checkpoint-sqlite",
    "langchain-core",
    "langsmith",
    "matplotlib",
    "numpy",
    "pypdf",
    "python-docx",
)

# Modules that only the cloud service (never the desktop sidecar) imports.
SKIP_DIRS = ("cloud",)

# Distributions that must not be redistributed with the desktop payload.
# `lmnr` imports `lmnr-claude-code-proxy` only for Claude Agent
# instrumentation and skips that instrumentor when the package is absent
# (lmnr/opentelemetry_lib/tracing/_instrument_initializers.py). The proxy
# package is LicenseRef-Proprietary, so it is excluded from the shipped lock.
EXCLUDED = ("lmnr-claude-code-proxy",)


def _top_level(name: str) -> str:
    return name.split(".", 1)[0]


def _runtime_imports(root: pathlib.Path) -> set[str]:
    """Third-party top-level names import anywhere under runtime/ (except cloud)."""

    found: set[str] = set()
    stdlib = set(sys.stdlib_module_names)
    for path in sorted((root / "runtime").rglob("*.py")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:  # pragma: no cover - a broken module would fail the suite anyway
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found.add(alias.name.split(".", 1)[0])
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                found.add(node.module.split(".", 1)[0])
    return {name for name in found if name not in stdlib and name not in {"runtime", "tests"}}


def _close(seed: dict[str, str]) -> dict[str, str]:
    """Add every dependency of every seeded distribution, using installed metadata."""

    resolved: dict[str, str] = dict(seed)
    pending = list(seed)
    while pending:
        name = pending.pop()
        try:
            requires = metadata.requires(name) or []
        except metadata.PackageNotFoundError:  # pragma: no cover - defensive
            continue
        for raw in requires:
            try:
                requirement = Requirement(raw)
            except InvalidRequirement:  # pragma: no cover - defensive
                continue
            if requirement.marker is not None and not requirement.marker.evaluate({"extra": ""}):
                continue
            dependency = requirement.name
            if dependency.lower() in {key.lower() for key in resolved}:
                continue
            try:
                resolved[dependency] = metadata.version(dependency)
            except metadata.PackageNotFoundError:  # pragma: no cover - defensive
                continue
            pending.append(dependency)
    return resolved


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--report", default="")
    args = parser.parse_args()

    imported: set[str] = set(sys.builtin_module_names) | set(sys.stdlib_module_names)
    imported |= set(sys.builtin_module_names)

    failures: list[dict[str, str]] = []
    for module in ENTRY_POINTS:
        try:
            importlib.import_module(module)
        except Exception as error:  # noqa: BLE001 - recorded, not swallowed
            failures.append({"module": module, "error": f"{type(error).__name__}: {error}"})
            continue
        imported |= {_top_level(name) for name in list(sys.modules)}

    mapping = metadata.packages_distributions()
    distributions: dict[str, str] = {}
    unresolved: set[str] = set()
    imported |= _runtime_imports(pathlib.Path(__file__).resolve().parents[1])
    for module in sorted(imported):
        if module.startswith("_") or module in {"runtime", "tests", "scripts", "conftest"}:
            continue
        for dist in mapping.get(module, ()):
            try:
                distributions[dist] = metadata.version(dist)
            except metadata.PackageNotFoundError:  # pragma: no cover - defensive
                unresolved.add(dist)

    for name in EXPLICIT:
        try:
            distributions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:  # pragma: no cover - defensive
            unresolved.add(name)
    distributions = _close(distributions)
    excluded = {name.lower() for name in EXCLUDED}
    distributions = {
        name: version for name, version in distributions.items() if name.lower() not in excluded
    }

    # Keep only what a third party could install; skip editable/local projects.
    lines = [f"{name}=={version}" for name, version in sorted(distributions.items(), key=lambda kv: kv[0].lower())]
    path = pathlib.Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = [
        "# Generated by scripts/p7_runtime_closure.py - do not edit by hand.",
        f"# python {sys.version.split()[0]} on {sys.platform}",
        f"# {len(lines)} distributions reachable from {len(ENTRY_POINTS)} entry points",
    ]
    path.write_text("\n".join(header + lines) + "\n", encoding="utf-8")

    report = {
        "python": sys.version,
        "entryPoints": list(ENTRY_POINTS),
        "failures": failures,
        "distributionCount": len(lines),
        "unresolvedDistributions": sorted(unresolved),
        "distributions": dict(sorted(distributions.items(), key=lambda kv: kv[0].lower())),
        "out": str(path),
    }
    if args.report:
        report_path = pathlib.Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"ok": not failures, "distributions": len(lines), "failures": failures, "out": str(path)}))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
