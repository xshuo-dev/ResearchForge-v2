#!/usr/bin/env python3
"""P0-B: probe the installed OpenHands SDK surface.

Answers the questions P0-B depends on, from the installed artifact rather than
from documentation:
  * which packages/versions are importable,
  * what the agent loop API looks like (Conversation / LLM / Agent),
  * which tools exist and what they do on Windows,
  * what event types exist (for the rf.task.event.v1 mapping),
  * whether the action/observation types project: terminal, file edit, task tracker.

Output: evidence/p0b_sdk_surface.json
"""
from __future__ import annotations

import importlib
import inspect
import json
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence" / "p0b_sdk_surface.json"

PACKAGES = [
    "openhands.sdk",
    "openhands.sdk.event",
    "openhands.tools",
    "openhands.tools.terminal",
    "openhands.tools.file_editor",
    "openhands.tools.task_tracker",
    "openhands.tools.bash",
    "openhands.tools.grep",
    "openhands.tools.glob",
    "openhands.tools.think",
    "litellm",
    "pydantic",
    "mcp",
    "fastmcp",
]


def public(obj) -> list[str]:
    return sorted(n for n in dir(obj) if not n.startswith("_"))


def describe_module(name: str) -> dict:
    try:
        mod = importlib.import_module(name)
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        return {"import": "FAILED", "error": f"{type(exc).__name__}: {exc}"}
    info = {
        "import": "ok",
        "file": getattr(mod, "__file__", None),
        "exports": public(mod)[:200],
    }
    classes = {}
    for attr in public(mod):
        obj = getattr(mod, attr, None)
        if inspect.isclass(obj) and getattr(obj, "__module__", "") == name:
            entry = {}
            try:
                sig = str(inspect.signature(obj.__init__))
                entry["init_signature"] = sig
            except Exception:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
                pass
            fields = getattr(obj, "model_fields", None)
            if fields:
                entry["pydantic_fields"] = sorted(fields)
            classes[attr] = entry
    if classes:
        info["classes"] = classes
    functions = [
        a
        for a in public(mod)
        if inspect.isfunction(getattr(mod, a, None))
        and getattr(getattr(mod, a), "__module__", "") == name
    ]
    if functions:
        info["functions"] = functions
    return info


def main() -> int:
    report: dict = {
        "python": sys.version,
        "executable": sys.executable,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "modules": {},
        "versions": {},
    }

    for name in PACKAGES:
        report["modules"][name] = describe_module(name)

    for dist in [
        "openhands-sdk",
        "openhands-tools",
        "litellm",
        "pydantic",
        "fastmcp",
        "mcp",
        "browser-use",
        "func-timeout",
        "psutil",
    ]:
        try:
            from importlib.metadata import version

            report["versions"][dist] = version(dist)
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            report["versions"][dist] = f"<not installed: {exc}>"

    # Event types are what the RuntimeAdapter has to translate.
    try:
        from openhands.sdk import event as sdk_event

        kinds = {}
        for attr in public(sdk_event):
            obj = getattr(sdk_event, attr)
            if inspect.isclass(obj) and issubclass(obj, BaseException):
                continue
            if inspect.isclass(obj) and hasattr(obj, "model_fields"):
                kinds[attr] = {
                    "module": getattr(obj, "__module__", ""),
                    "fields": sorted(obj.model_fields),
                    "bases": [b.__name__ for b in obj.__bases__],
                }
        report["event_classes"] = kinds
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        report["event_classes_error"] = f"{type(exc).__name__}: {exc}"

    # Which concrete tools ship, and how do they run commands on Windows?
    try:
        import openhands.tools as tools_pkg

        report["tools_package_exports"] = public(tools_pkg)
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        report["tools_package_error"] = f"{type(exc).__name__}: {exc}"

    for mod_name in ("openhands.tools.terminal.definition", "openhands.tools.terminal.impl"):
        try:
            mod = importlib.import_module(mod_name)
            report.setdefault("terminal_files", {})[mod_name] = {
                "file": mod.__file__,
                "exports": public(mod),
            }
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
            report.setdefault("terminal_files", {})[mod_name] = {
                "error": f"{type(exc).__name__}: {exc}"
            }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {OUT}")
    for k, v in report["versions"].items():
        print(f"  {k:20s} {v}")
    print("\nmodule import status:")
    for name, info in report["modules"].items():
        print(f"  {name:34s} {info['import']}")
    print(f"\nevent classes: {len(report.get('event_classes') or {})}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
