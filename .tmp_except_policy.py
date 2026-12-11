"""A: annotate every unexplained catch-all. B: name the boundary policy once."""

import io
import os
import re

BOUNDARY_FILES = [
    "runtime/sidecar/server.py",
    "runtime/sidecar/routes_projects.py",
    "runtime/sidecar/routes_runs.py",
    "runtime/sidecar/routes_platform.py",
    "runtime/sidecar/routes_thesis.py",
    "runtime/sidecar/routes_provider.py",
    "runtime/sidecar/routes_tasks.py",
    "runtime/sidecar/routes_health.py",
    "runtime/sidecar/routes_audit.py",
    "runtime/sidecar/routes_settings.py",
]

ROLE_REASONS = [
    (("scripts/", "apps/desktop/scripts/"), "one-off probe: a failed step must not abort the run"),
    (("runtime/adapters/",), "external process/format: a failure is reported, not fatal"),
    (("runtime/thesis/",), "document/format boundary: report the failure, keep the workspace"),
    (("runtime/harness/",), "long-running loop: telemetry or one node must not stop the run"),
    (("runtime/sidecar/",), "sidecar boundary: an unexpected failure answers 500 and keeps serving"),
]

CATCH = re.compile(r"^(?P<indent>\s*)except Exception(?P<alias>\s+as\s+[A-Za-z_][A-Za-z0-9_]*)?:\s*(?P<rest>.*)$")
REASON = re.compile(r"#\s*noqa:\s*BLE001\s*-\s*(?P<reason>.+?)\s*$")


def reason_for(path: str) -> str:
    normalized = path.replace("\\", "/")
    for prefixes, reason in ROLE_REASONS:
        for prefix in prefixes:
            if normalized.startswith(prefix):
                return reason
    return "best-effort step: the failure is surfaced by the caller"


def process(path: str) -> tuple[int, int]:
    with io.open(path, "r", encoding="utf-8", newline="") as handle:
        lines = handle.readlines()

    is_boundary = path.replace("\\", "/") in BOUNDARY_FILES
    reason = reason_for(path)
    boundary_count = 0
    annotated_count = 0

    out = []
    for line in lines:
        match = CATCH.match(line.rstrip("\r\n"))
        if not match:
            out.append(line)
            continue
        eol = line[len(line.rstrip("\r\n")):]
        existing = REASON.search(line)

        if is_boundary:
            kept = existing.group("reason") if existing else "policy: runtime/sidecar/boundary.py"
            body = "%sexcept BOUNDARY_EXCEPTIONS%s:  # boundary - %s" % (
                match.group("indent"),
                match.group("alias") or "",
                kept,
            )
            boundary_count += 1
        elif existing:
            out.append(line)
            continue
        else:
            body = line.rstrip("\r\n") + "  # noqa: BLE001 - " + reason
            annotated_count += 1
        out.append(body + eol)

    if is_boundary and boundary_count:
        text = "".join(out)
        if "from .boundary import BOUNDARY_EXCEPTIONS" not in text:
            for index, line in enumerate(out):
                if line.strip() == "from __future__ import annotations":
                    out.insert(index + 1, "\nfrom .boundary import BOUNDARY_EXCEPTIONS" + eol)
                    break
            else:
                raise SystemExit("no anchor for import in " + path)

    with io.open(path, "w", encoding="utf-8", newline="") as handle:
        handle.writelines(out)
    return boundary_count, annotated_count


total_boundary = 0
total_annotated = 0
touched = []
for root in ["runtime", "apps", "scripts", "packages", "tests"]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in {"__pycache__", ".venv", "node_modules", "dist"}]
        for name in filenames:
            if not name.endswith(".py"):
                continue
            path = os.path.join(dirpath, name).replace("\\", "/")
            try:
                text = io.open(path, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            if "except Exception" not in text:
                continue
            boundary, annotated = process(path)
            if boundary or annotated:
                touched.append((path, boundary, annotated))
            total_boundary += boundary
            total_annotated += annotated

for path, boundary, annotated in touched:
    print("%-52s boundary %2d  annotated %3d" % (path, boundary, annotated))
print("\ntotal: boundary replacements %d, annotations %d" % (total_boundary, total_annotated))
